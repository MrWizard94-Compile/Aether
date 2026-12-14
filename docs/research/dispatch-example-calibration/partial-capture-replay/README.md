# Dispatch calibration replay through bounded capture

This is a repeat of the [existing public task](../README.md) on the
published bounded capture entry point, not an independent task or holdout.
Both CPU-only Granite 3.3 8B completions ran on authenticated loopback
with the pinned original protocol, product CLI, and model weights.
There was one call per arm, no retry, and no API spend. The same source
and byte-identical per-arm request packets were used. Both replies
finished normally and produced the same edits as in the earlier run.
No response triggered the partial-body path during this model run; that
path remains covered by the separate transport controls.

| Arm | Verified result | Prompt / completion tokens | Time |
| --- | --- | ---: | ---: |
| Text | No source changes proposed | 659 / 73 | 52.406 s |
| Semantic | Wrong. Helper 83/83; dispatch 11/16; transport 7/8 | 721 / 70 | 65.813 s |

The semantic candidate produced the same artifact as before. Neither
arm solved the task. Both model replies reported zero cached prompt
tokens. Timings are single-run observations, not a speed comparison.
No additional setup failure occurred in the invocation. The runner
process exited as recorded after the controller shut it down.

The [index](evidence-index.json) binds the [encoded ZIP](evidence.zip.b64)
and all 70 captured files (69 runner files and the invocation transcript).
The public archive masks local folder prefixes only; source, requests,
model reply content, refusals, and per-case judge outcomes are retained.
The earlier archive is unchanged. These observations do not establish
a productivity advantage or supply an independent trial.
