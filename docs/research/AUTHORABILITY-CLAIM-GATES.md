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
