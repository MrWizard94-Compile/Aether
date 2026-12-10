# Aether workflow effectiveness: claim and replication gates

Status: **prospective design, not a sealed registration or a result**.
Previous exploratory tasks, and all replays of them, are calibration only.
Use local inference only. Freeze missing inputs before held-out collection.

## Question and fair comparison

With the same local model and identical Aether code, does the semantic
workspace improve verified completion over well-supported text editing?
Hold fixtures, model, language, budgets, and verification opportunities fixed.

- Text baseline: numbered source, deterministic search, multi-file diff
  submission, actionable patch feedback, and compile/test access.
- Semantic workflow: identical text reads, search and verification, plus
  typed inspection and validated coordinated semantic writes. Unsupported
  edits count against it, with no automatic text fallback.

Match onboarding, context/output caps, tool/candidate/repair limits, and time
limits. Preflight every fixture in every arm without calling the model. Both
adapters must accept valid actions and expose errors; disclose unsupported
edits. The primary contrast compares workflows, not individual features.
Separately register ablations for inspection and write effects. This is not
the existing Rust/Aether protocol and cannot prove more model intelligence.

## Corpus, scoring, and allocation

Use held-out, independently sourced task clusters across at least four
practical families: cross-package changes, API/data evolution, application
behavior and state/persistence. Include multiple codebases/applications.
Record provenance, exposure risk and exclusions before data collection.
Do not count sibling variants or seeds as independent tasks. Hold out entire
clusters; separate calibration, primary holdout and replication.

Pair both conditions on each task, model and seed, balance order within
family, and reset workdirs, model sessions and caches. A grader blind to arm
and model must check build, hidden behavior and regression tests, and edit
scope; accept behaviorally equivalent permitted changes. Calibrate using
intended and alternative passes and wrong/no-op/incomplete/collateral
failures. Seal the implementations and expected behavior before inference.

Account for every allocated trial, including unsupported, rejected, invalid,
timed out, infrastructure errors and incomplete. Retain original prompts,
replies, patches, tests, scores and configuration digests; capture observed
tokens, elapsed time, tool/repair counts and intervention. Use null for
unreported quantities. Label outages separately without dropping them from
the primary denominator. Append results and negative findings to GitHub,
including failed preflights, never just successful trials.

For the local rehearsal, a v2 paired ledger must verify each blind receipt
and its raw phase logs in the
[private archive format](authorability-sourcing/BLIND-JUDGE.md). It keeps
judge timeouts distinct from assignments that never reached the judge.
This is descriptive reconciliation, not a study seal or attribution of
runtime failures to either workflow.

An offline [model-facing port](../../tools/authorability_model_port.py) checks
the shared navigation and submission boundary before an actual runner is
attached. Both workflows read the same pre-admitted in-memory unit map.
Requests name unit IDs, not paths. The port has no scorer, outcome mapping,
file access, process execution, writer, or model client. It accepts one
arm-specific candidate for external validation; receipt does not mean the
candidate compiled or passed. [Synthetic controls](../../tools/test-authorability-model-port.py)
cover equal navigation, denial of access to a colocated synthetic oracle,
invalid requests consuming a call, size limits, and no cross-arm fallback.
The [scripted journey](../../tools/test-authorability-port-journey.py) runs a
stand-in subprocess with only the mode and exchanges on its input pipe.
The semantic arm can request an admitted workspace proof. The normal Git
and Aether writers independently produce identical source bytes and a
matching compiled app. A separately invoked grader receives the artifact,
not an arm label, and rejects the unchanged app. That verifies wiring on
one public fixture, not process sandboxing, hidden behavioral coverage,
live model budget enforcement, or any effectiveness claim.

An offline [structured operand rehearsal](structured-operand-qualification/README.md)
uses the same bounded JSON contract in both arms and retains incorrect but
syntactically valid choices for separate behavior grading. This narrowly tests
the format boundary, not model performance or general edit expressiveness.

An offline [numeric example audit](../../tools/authorability_example_partition.py)
can check a trusted pre-inference receipt before attaching a small set of
behavioral examples to both prompts. The model-facing output contains only
the visible examples, in a canonical order. Scored inputs, control observations,
and coverage stay with the study operator. The audit rejects duplicate
surface/input pairs, reference mismatches, and example or scoring partitions
that miss a declared failure control. At least two distinct inputs for each
surface in each partition are required. This checks the receipt, not the
provenance of the oracle or the quality of a full task corpus. The
[synthetic tests](../../tools/test-authorability-example-partition.py)
do not run a model or reclassify previously exposed data.

## Decision and stop rules

- Primary endpoint: paired absolute difference in final verified pass rates.
  A scoped positive claim requires at least a 10 percentage-point observed
  gain, a two-sided 95% task-cluster interval wholly above zero, and positive
  estimates in both preassigned disjoint holdout blocks. Report counts,
  discordance, intervals, and all family results. A material regression
  limits claim scope; define that margin before the lock.
- Simulate the exact paired analysis before the lock over plausible baseline,
  discordance, cluster and failure scenarios. Pick a fixed sample with at
  least 80% power for a prespecified plausible effect larger than the
  minimum practical threshold. If fixed resources cannot support it, report
  only preliminary evidence. Freeze sample size, family weights, estimator
  and uncertainty implementation, resource limits and simulation assumptions.
  Do not stop or add tasks in response to favorable or unfavorable outcomes.
- Claims beyond the first model require an independently rerunnable,
  separately registered replication using distinct local weights and
  disjoint task clusters. Publish nulls and contradictions. Don't keep
  sampling until something is significant; a fixed study can honestly end
  inconclusive or negative.
- A token or timing efficiency claim requires its own correctness
  noninferiority margin and uncertainty, not just fewer tokens on a few
  tasks. Report all-trial costs, supplemented by successful-only costs.
  A throughput claim needs verified outcomes per common compute/time budget.
- Publish the frozen protocol, analysis plan and sealed asset digests before
  confirmatory inference. Publish the full authorized evidence and an
  independent reproduction receipt afterwards. Source validation and GitHub
  CI validate tooling and archive integrity, not the measured effect.

## Intake preview for disjoint waves

The [two-arm inventory preview](../../tools/authorability_heldout_intake.py)
is an offline check before sealed registration. It is separate from the
four-arm Rust/Aether mechanics allocator. It holds exact source, judge,
weights and pair seed fixed across a task's two arms; it balances which
arm goes first within every family/block/wave cell. Task rows can be
submitted in any order without changing the preview.

Pass a UTF-8 JSON object with schema `aether.authorability-heldout-intake/v1`.
Provide a prospectively chosen `allocation_seed_sha256`, the
`power_design_sha256` of the separate analysis plan, and distinct
`model_weights_sha256` entries for `primary` and `replication`.
`clusters_per_cell` is an even count drawn from the power design, not
selected by this tool. `calibration` enumerates prior cluster/source pairs.
Each `tasks` row names a task, cluster, application, family, wave, block and
exposure, and pins the source snapshot, sealed judge bundle and provenance
record. Only `withheld_attested` records qualify for the preview. The schema
and refusal tests give the exact field names and allowed values.

This rejects explicitly reused cluster identifiers and byte-identical source
snapshots across calibration and both waves, together with duplicate task
identities and judge bundles. These are minimum mechanical checks: a human
review must confirm real cluster independence, withheld exposure, equivalent
judging across arms, appropriate power and integrity of the attested assets.
A fabricated hash or renamed sibling task cannot make a valid corpus. A
preview does not authorize model calls, certify sample size, or measure an
effect. This submission includes synthetic validator tests only.

    python -B tools/authorability_heldout_intake.py PROPOSED_INTAKE.json
    python -B tools/test-authorability-heldout-intake.py

A [disposable Ledger calibration](cross-package-ledger-calibration/README.md)
exercises authored cross-package acceptance with an independent primitive
verifier. It supplies no model outcome and is ineligible for the holdout.

### Paired outcome reconciliation

The [paired-count reducer](../../tools/authorability_paired_counts.py)
independently reconstructs the exact preview and requires one terminal
outcome for every assigned episode before producing counts. It reports both
pass, text only, semantic only, and neither pass separately for each wave,
each block, and each task family. Unsupported edits, timeouts and runtime
errors stay in the denominator. Missing token and elapsed-time values stay
null, rather than silently becoming zero.

The outcome ledger uses `aether.authorability-paired-outcomes/v1` and
binds the canonical preview digest as `preview_sha256`. Each row pins
its complete attempt trace and the assigned judge package. A judged
outcome also pins the candidate and blind judge receipt. Trace and receipt
envelopes must include their unique episode identity; duplicate digests
are refused. Reconciliation verifies identities and pin consistency,
not the contents, sealing, or trustworthiness of a hash's external asset.
Inputs are either synthetic controls or explicitly unsealed observations.

    python -B tools/authorability_paired_counts.py PROPOSED_INTAKE.json ALL_OUTCOMES.json
    python -B tools/test-authorability-paired-counts.py

The reducer outputs descriptive counts only. A separate, pre-fixed
stratified analysis and validation of sealed task, runtime and judge
assets are still required before computing inferential results.

See the [public source and exposure audit](authorability-sourcing/README.md) before converting source candidates into tasks.

The [compact two-unit thermostat calibration](thermostat-compact-preflight/README.md)
kept both model replies within the predeclared limits and refused both at
the shared syntax boundary. It confirms neither edit effectiveness nor a
productivity advantage, and is excluded from the held-out waves.

The [dispatch public calibration](dispatch-example-calibration/README.md)
qualifies shared examples and disjoint scored probes against actual compiler
and writer controls. A separate archived local Granite pair failed to solve
the task in either workflow. Neither phase is held-out evidence or supports
an effectiveness claim.

### Verify the actual held-out asset bytes

A registration preview validates the proposed identities, not the files.
The separate local byte check verifies each claimed source snapshot,
judge bundle, provenance record and power-design asset **before** any
inference. Put the exact serialized assets in a trusted local directory
as lowercase `SHA256.blob` files. The tool does not unpack or execute the
files and does not need to publish their names, locations, or contents.
It reconstructs the preview and writes a compact receipt with its digest,
the asset-set digest, role totals and byte count. Reused digests across
roles, missing data, corruption and budget overflow refuse the check.

    python -B tools/authorability_heldout_assets.py PROPOSED_INTAKE.json LOCAL_ASSET_DIR
    python -B tools/test-authorability-heldout-assets.py

Use a stable, access-controlled directory rather than a shared writable
staging area. This check does not enforce sealing or blindness, prove
independence, inspect opaque asset contents, or verify model weights.
Calibration exclusions still rely on the reviewed prior exposure ledger.
Model/runtime pins, real provenance and independent grading must be
approved separately before any held-out execution.
