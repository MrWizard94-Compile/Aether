
# Dispatch priority: shared-example calibration

This is a **public calibration**, not a held-out task. It asks for a coordinated edit to the dispatch app and a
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
Only the workstation directory prefix is masked. No model was invoked
during offline preflight. There was no API spend in either phase.

Run from the repository root using the historical pinned CLI binary
identified in the offline freeze and a new, nonexistent output directory:

    python -B docs/research/dispatch-example-calibration/preflight.py . PINNED_AETHER_CLI NEW_OUTPUT

## Local model result

One fresh Granite 3.3 8B run per arm, no retries, authenticated loopback
only. Both arms received the exact same eight visible examples and closed
reply schema. The semantic arm additionally received the verified caller
binding facts. The prompts contained no scored probes or authored answers.
Both replies matched the schema and finished within the budget; neither
solved the task.

| Workflow | Verified outcome | Prompt + reply tokens | Response time |
| --- | --- | ---: | ---: |
| Text | Repeated both existing statements. No candidate was submitted. | 659 + 73 | 42.406 s |
| Semantic | Correctly made the helper use the caller's limit, but set the app limit to 1 instead of 7. | 721 + 70 | 44.969 s |

The semantic candidate compiled and matched the independent stage-0 build.
It passed all 83 public and scored helper probes, 11/16 numeric dispatch
probes (9/12 scored), and 7/8 transport checks. These are diagnostic case
counts within one task, not independent wins. Both completions started
with zero cached prompt tokens. One Python launcher import failed before
any model request and is preserved with the exact earlier source and
traceback; it is not a model attempt.

The [admission record](admission.json), [terminal outcomes](outcomes.json)
and [live archive index](live-evidence-index.json) bind the complete
captured prompts, replies, timings, write decisions, compiler results,
and grading cases. The shared examples got neither workflow to a verified
solution. This single public pair does not isolate the causal effect of
adding examples, establish a productivity advantage, or qualify for the
held-out study.

To independently check both published archives and their top-level summary
copies without unpacking or invoking any model, run from the repository root:

    python -B docs/research/dispatch-example-calibration/verify_archive.py
    python -B docs/research/dispatch-example-calibration/test_verify_archive.py

The verifier checks all published member digests against the two reported
indexes. It does not have the private originals, authenticate the indexes
independently of the Git revision, or reproduce the model decisions.

After reproducing the offline preflight into OFFLINE_OUTPUT, the recorded
local runner can reproduce the setup (timings are workstation-dependent):

    python -B docs/research/dispatch-example-calibration/live.py STUDY_ROOT . PINNED_AETHER_CLI NEW_OUTPUT OFFLINE_OUTPUT

Future invocations of the local runner keep the bounded body prefix on an
incomplete read in a separate private file and record its terminal transport
status. A known literal credential echo, or its possible truncated suffix
at the end of an incomplete body, withholds the whole prefix. This is not
general secret detection; review files before publishing. The remaining
budget is used for body waits; this is not a hard whole-HTTP or process
deadline. The archive packer refuses a folder containing raw partial replies before
writing either archive. Keep those originals and review any proposed
publication separately. The frozen historical archives are unchanged.
