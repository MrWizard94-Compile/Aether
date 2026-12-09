# Local model-port transport check, December 9

**Calibration only.** Granite 3.3 8B Instruct Q4_K_M ran on a loopback
server with four CPU threads. This was one already published fixture and a
fixed arm order. It tests transport and source observation, not whether
Aether improves productivity or verified edits.

| Workflow | Calls | Prompt tokens | Generated tokens | Measured request time | Result |
| --- | ---: | ---: | ---: | ---: | --- |
| Text | 4 | 872 | 60 | 42.656 s | Reached call cap |
| Semantic | 4 | 980 | 60 | 47.859 s | Reached call cap |

All eight requests returned HTTP 200 and a valid list action. Both sessions
listed units four times and never read the requested source or submitted
a report. Neither writer or judge was invoked. The times and token counts
are transport measurements from this one rehearsal, not an efficiency
comparison. The semantic system prompt also includes an optional inspection
action, and the constrained action list put list first in both arms; the
observed repetition alone cannot separate grammar, prompting and model
effects.

The original wrapper stopped before generation because its HTTP helper
shadowed the imported module. The [archive index](archive-index.json)
includes that attempt and all eight later requests, raw model responses,
port replies, token/timing receipts, model pins and runtime logs. The only
public redactions remove workstation path prefixes; Git normalizes the runner log to LF. The read/report task
and proof come from the [public scripted journey](../../../../tools/test-authorability-port-journey.py);
none of the private tasks, keys or hidden rubrics were used.

Next calibration: give both arms the same explicit navigation state and
remove redundant list after a successful inventory. Counterbalance action
ordering and arm order before attributing any failure to the environment.
Do not promote calibration outcomes into confirmatory study evidence.
