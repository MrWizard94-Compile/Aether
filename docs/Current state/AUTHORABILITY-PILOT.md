# Aether authorability: four-condition pilot protocol

Status: **offline preparation only**. This is a reproducible, preregisterable
pilot, not empirical evidence and not authorization to contact a model provider.
The scripted adapters and matched Rust controls do not measure model skill,
speed, token savings, or advantage.

A separate [two-arm local exploration](../research/aether-local-pilot-2026-12-08/README.md)
recorded 16 actual model attempts on two small task families. It is neither
a run of this four-condition protocol nor a general productivity estimate.
Its mixed results and all failures remain part of the evidence.

A separate [prospective effectiveness design](../research/AUTHORABILITY-CLAIM-GATES.md)
defines publication and claim gates for a stronger same-language workflow comparison.
It has not yet been sealed or run and does not replace this four-condition protocol.

## Conditions and contrasts

| ID | Language | Read | Write |
| --- | --- | --- | --- |
| A | Rust 1.88.0 | Text | Text patch |
| B | Aether | Text | Text patch |
| C | Aether | Typed structure plus the same text surface as B | Text patch |
| D | Aether | Same read tools as C | Validated structural edits only |

Analyze B−A as a *language-and-ecosystem* contrast, C−B as the incremental
availability of typed inspection, and D−C as structural versus textual writes
when both have typed inspection. D's unsupported edits count against D in the
main denominator. No automatic text fallback. Do not use D−A alone to
attribute an effect to structural edits, or generalize to language families.

## Freeze the study before seeing outputs

1. Run the [existing offline mechanics](../../tools/authoring-bench/README.md)
   from a clean relevant source tree. Run both the three scripted Aether
   adapters and the matched Rust comparison. Preserve their JSON separately as
   preflight evidence, not as model observations. Archive the paired report
   and record the exact Aether revision and digest of the Rust toolchain,
   source fixtures, judges, adapter and prompt templates.
2. Pick one exact model revision and one request configuration (sampling,
   reasoning, context size, initial instruction template, timeout). Match
   them across all conditions. Archive the quantifiable context and output
   limits, action and repair budget, wall-clock limit, exposed tools, platform
   and offline reference material per arm; do not treat different-length
   language tutorials as equal merely because their file counts match.
3. Declare no model-task familiarity evidence unless actually collected.
   Reuse the same neutral task instruction from the matched corpus across all
   arms; provide each initial source only in its own language. Start each
   trial from a fresh copy with no previous trial transcript, source diff,
   outcome, expected output or judge implementation. Reset workdir and guest
   grants. Expose the same read scope and verification opportunity (compile and
   run); Rust/Aether diagnostic and tool differences belong to their condition.
4. Run one complete four-sequence block for each included variant, with fresh
   isolated sessions. In each sequence use the order in the generated matrix,
   counterbalancing condition order and every ordered adjacent pair. Use a
   pilot only to estimate feasibility and variance. Six variants are **two
   families**, not six independent workloads. Do not replace, exclude, or add
   variants within a frozen experiment in response to their results.

Generate a deterministic allocation from the reviewed paired report (this
only writes JSON to stdout; it launches nothing):

```sh
python3 -B tools/authoring-bench/compare_rust.py \
  --aether target/debug/aether --rustc /path/to/standalone/bin/rustc > paired.json
python3 -B tools/preregister-authorability.py paired.json > study-allocation.json
```

Run `python3 -B tools/preregister-authorability.py --self-test` for fast
synthetic validation of negative report cases and schedule balance; this does
not replace the fresh paired mechanics command.

Archive the exact allocation, paired report, preregistration details above
and a hash of the complete experiment configuration before any live trial.
The allocation verifies the recorded offline rows against the current fixture
contract and fixes arm sequence, repeat and variant order. It does not
authenticate the paired report or supply a model adapter, enforce permissions,
or attest that an empirical trial ran. A fresh offline run is the executable
preflight. Live collection remains blocked until model access is separately
authorized and a condition-isolating adapter and sealed judge are tested.

## Outcomes and analysis

A submission passes only if a judge not exposed to the model observes valid
source, the required behavior on the same inputs, and no out-of-scope
modification. Keep the existing fixed expected result vectors and use a
private per-language edit-scope oracle independent of the candidate writer.
Calibrate both using the offline intended, wrong, incomplete, no-op and
collateral controls. The current offline judge expects the specifically
reviewed edits, not arbitrary equivalent implementations. For a broader
study, separately prototype a judge that accepts permitted alternative edits;
do not silently change the acceptance rule mid-study.

Record one row per allocated trial, including unsuccessful trials: task
family, task variant, sequence, condition, model identity, fixture hash,
first submitted candidate pass, final pass, stop reason (including
unsupported, timed out, provider error, attempts exhausted), verification
attempt count, repair count, invalid write attempts, tool calls, judged
collateral changes, regressions and human interventions. Record elapsed
wall-clock time through verification, retaining failures and the time cap
separately from successful time-to-verified results. Record provider-reported
input, output and any separately reported reasoning/cache tokens without
double counting; unreported values are null, never zero. Track document and
tool-output context bytes separately; bytes are not tokens.

Primary outcome: final verified pass per allocated trial. Also report
first-submission pass and unsupported counts using the same allocation.
For every contrast report paired raw counts, failures by reason and
family-level results before any overall summary. Repeats of one variant
are repeated measurements, not distinct task families. Report both all
allocated trials (failures retained) and a labeled operational-availability
sensitivity analysis if a provider outage prevented exposure. Any timeout,
intervention, judge alteration, tool fallback or mismatch is reported, not
discarded. Publish no model-performance claim based on the scripted controls.

## Offline accounting of complete outcomes

`tools/analyze-authorability.py` joins a judge-produced outcome ledger
against the **file-byte SHA-256** of the frozen allocation (pin it before
trials; do not recompute the pinned value after observation). It refuses
missing, duplicate, drifted, or contradictory rows. Each row carries the
task, sequence, condition, frozen initial-source SHA-256, first-pass and
final-pass Booleans, stop reason, and input/output token, tool-call, and
elapsed-ms counters. Use JSON null for a counter not reported. The
`aether.authorability-outcomes/v1` ledger includes `allocation_sha256`,
`mode`, and `outcomes`; `recorded_trial_observations` also requires the
frozen configuration file and a separately recorded SHA-256, passed via
`--configuration PATH` and `--configuration-sha256 SHA256`. The reducer
checks that the exact configuration bytes and the ledger's
`configuration_sha256` both match that pre-observation pin. Do not take
the expected digest from the ledger. Use configuration schema
aether.authorability-configuration/v1. It binds the frozen allocation SHA-256,
one model_revision, one platform, and SHA-256 pins for the request parameters,
neutral prompt, condition adapter and sealed judge (request_parameters_sha256,
neutral_prompt_sha256, adapter_sha256, sealed_judge_sha256). Supply
arm_reference_sha256 as an A/B/C/D digest map, and one shared limits object
with max_context_tokens, max_output_tokens, max_tool_calls, max_repairs and
max_elapsed_ms. Archive the original inputs separately. The reducer verifies
this contract and refuses unequal arm-specific limit overrides; it cannot
attest that the model, tools and judge actually honored these values.
Synthetic data are explicitly labeled
`synthetic_self_test` and do not carry a trial configuration digest.

The reducer reports primary counts for every allocated trial, paired
counts by variant and sequence for B-A/C-B/D-C, and the same primary
paired counts grouped by family. The exposed-pairs sensitivity excludes
only pairs with a pre-exposure provider outage, and counts the exclusions.
It does not authenticate judge execution, enforce the frozen model
configuration during execution, estimate power or effect uncertainty, or run
a model.
Test it using `python3 -B tools/test-analyze-authorability.py`.
