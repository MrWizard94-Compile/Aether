# Local refactor on Aether's shipped graph library

This exploratory comparison uses the exact same six-unit graph project
from accepted main for both arms. The requested change renames the exported
topological-order function, preserving behavior and updating the shipped
main and test callers. The two workflows differ in what the model
sees and approves after selecting the export: exact text search hits
and chosen occurrence slots for Git, or a report from Aether's
digest-bound project rename plan for the semantic writer. The host
mechanically turns selected text occurrences into a Git diff or
materializes the approved Aether plan. The model does not supply
arbitrary patches, commands, or code. These are two steps with the same
call, token and wall-time limits, no corrective retries, on one known
public task in fixed text-first order.

| Workflow | Outcome | Model replies | Prompt tokens | Completion tokens | Summed model reply time (s) |
| --- | --- | ---: | ---: | ---: | ---: |
| text | pass | 2 | 711 | 59 | 37.890 |
| semantic | pass | 2 | 408 | 52 | 25.719 |

Before inference, authored controls exercised both real writers. Six
occurrences in three units changed, and both output trees had identical
source bytes, executable artifact and main output. The shipped test
passed in both; a partial edit omitting the test caller was rejected. The initial script expected the missing symbol in the message; the stable seed refusal was reconciled from the original receipts without rerunning the control.
A separate independent audit reproduced the candidate bytecode from the
bundle, including the declared test entry. The first audit correctly refused the graph record table under the primitive profile; both attempted audits and the record-values-only reconciliation are retained. In the live run, a separate
source scorer compared all six candidate units with the exact prevalidated
tree; this was not a fresh behavior run for a byte-identical candidate.
The full [archive index](archive-index.json) includes the locally executed
authored controls, model exchanges, pins, timings, and writer outcomes.
Auth credentials were not retained, paths were redacted, and duplicated
compiled artifacts remain indexed by raw digest.

The table is model time only. Creating the authored semantic plan took about 70 seconds on this computer, and applying it required compiler checks again. Git applied a small diff quickly; its separately validated path still built and ran the project tests. The runner did not measure balanced end-to-end wall time, including plan generation, so the smaller model context is not evidence of lower total latency.

No hosted inference or API spend. One already exposed fixture, two
constrained actions per arm, no independent tasks or second model, and
no claim about general correctness, efficiency or intelligence.
