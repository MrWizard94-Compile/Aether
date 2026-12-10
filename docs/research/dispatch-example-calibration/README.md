
# Dispatch priority: shared-example calibration

This is a new **public calibration fixture**, not a held-out task or a measured
model result. It asks for a coordinated edit to the dispatch app and a
separately callable policy. Priority becomes 60 only when units strictly
exceed the caller's limit; the app uses a limit of seven. Invalid console
input still returns zero. The main app alone cannot distinguish a reusable
policy from one that hardcodes the app's limit.

[Preflight](preflight.py) feeds two correct source variants and two
wrong-but-buildable variants through both the actual Git patch writer and
Aether project transaction. It also builds the untouched baseline. It
requires exact source scope and matching product and independent stage-0
artifacts, then executes the authored expectations independently in the
stage-0 runner. The correct variants compare against the caller's limit
or its existing value-preserving alias. The negative controls use the
old code, hardcode seven, or reverse the comparison. The hardcoded policy
passes all console probes but fails 19 separate scored helper probes
and two visible helper examples. Each correct variant passed all 99
numeric probes (8 public and 91 scored) plus 8 transport checks in each
writer. Every writer candidate agreed byte-for-byte with the independent
stage-0 build for the same source.

[Public examples](public-examples.json) are the exact serialized behavior
examples intended for **both** arms. They include the boundary and contrast
different caller limits. [Partition audit](partition-audit.json) records
coverage and control sensitivity without listing private probe inputs in
the prompt fragment. The separate scored probes are disjoint by
(surface, arguments); signed/invalid text transport cases are supplemental
checks. The probe contents themselves are public repository evidence, not
a sealed or independently sourced benchmark. A future local calibration
must assemble each prompt from explicit inputs, include the exact public
example bytes in both arms, and exclude preflight code, controls, answers,
and grading evidence from the two prompt payloads. The tested artifact and
root of the runner must not be writable by a model reply.

The [offline freeze](offline-freeze.json), [protocol](protocol.json),
[control summary](control-summary.json), and [evidence index](evidence-index.json)
record the inputs, pins, expected governance, and all original/published
file digests. The evidence archive includes build/transaction logs,
elapsed timings, source trees, authored candidates, and per-probe results.
Only the workstation directory prefix is masked. No model was invoked,
there was no API spend, and this result does not show a workflow advantage.

Run from the repository root using the historical pinned CLI binary
identified in the offline freeze and a new, nonexistent output directory:

    python -B docs/research/dispatch-example-calibration/preflight.py . PINNED_AETHER_CLI NEW_OUTPUT
