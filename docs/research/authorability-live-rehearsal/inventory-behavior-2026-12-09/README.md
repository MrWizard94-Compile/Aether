# Local inventory behavior: two real writers, same missed caller

Historical evidence from an exploratory local model run on the public
[Aether inventory app](https://github.com/MrWizard94-Compile/Aether/tree/046acab0cb161dbc703ec2d9414bb1c63913f5e8/showcases/arena_inventory).
The helper was to return left minus right; the app was to call it in reverse
argument order to return second quantity minus first, keeping malformed
input behavior. This is a two-file behavioral change, not a rename.

Both arms got the same numbered sources and two exact statement anchors.
The semantic arm also received a real typed projection of the stock
statement, from an explicitly wrapped copy of the exact library body, and
used a real digest-bound project transaction. The text arm used real Git
apply. The CLI cannot inspect the raw importing app in standalone mode, or
the library by itself without a main. Both refusals were retained. The app
therefore had an identical text presentation in both arms. The adapter
restored known indentation, did not rewrite operands, and ran no repairs.
One call per arm, same pinned Granite model, output cap, seed and deadline,
fixed semantic-first order, authenticated loopback only. No API spend.

| Workflow | Verified pass | Wrong app cases | Direct helper checks | Prompt + output tokens | Whole workflow (s) |
| --- | --- | ---: | --- | --- | ---: |
| Semantic | no | 90 / 106 | all 6 pass | 948 + 39 | 48.843 |
| Text | no | 90 / 106 | all 6 pass | 864 + 39 | 45.407 |

Both selected the same helper change and left the call site unchanged.
Both candidates built to identical bytes. Independent execution covered
all 100 ordered digit pairs and six malformed inputs. Equal digit pairs
and malformed inputs still pass; every distinct pair gives the opposite
sign. The helper-only check by itself would have missed this failure.
The ready-to-run authored pair passed both writers and matched independent
bytes; baseline, app-only and helper-only controls were rejected.
The scorer used the same assertions for both arms and did not feed
case labels or expected outputs back to the model.

The first preflight hit an inspector argument mistake and a bad oracle
predicate; the second stopped on a Python syntax error before execution;
the third showed that canonical truth branches cannot yield directly.
All are retained. They are harness calibration, not model attempts.
[Setup record](setup-observations.json), [authored controls](controls/controls.json),
[terminal outcomes](live/outcome.json), and [archive index](archive-index.json)
provide the full accounting. The local runner's unauthenticated probe
returned 401 and the owned runner exited; no key was archived.

This is one public fixture, not a held-out comparison or evidence of
an engine or productivity advantage. The live semantic packet happened
to change only one unit because the model proposed no app edit. The
authored controls show both writers could apply the complete two-unit change.

## Reproduce

Windows 11 build 26300, Intel Core i7-9700 (8 cores / 8 threads),
Python 3.10.11, pinned CLI, local Granite weights and runner from
[live admission](live/live-admission.json). Make the expected executable
and local model files available under the study root as named in the
controller, and use new output paths.

    python -B controller/inventory-behavior-v4-1900.py STUDY_ROOT AETHER_CHECKOUT NEW_CONTROLS prepare
    python -B controller/inventory-behavior-live-1900.py STUDY_ROOT AETHER_CHECKOUT NEW_TRIAL live NEW_CONTROLS

In [terminal outcomes](live/outcome.json), exact time is
`elapsed_ns`, subdivided into `reply_elapsed_ns`,
`writer_elapsed_ns` and `judge_elapsed_ns`.
`wrong_app_cases` is the number of mismatching cases and
`direct_helper_failed` is the failure count returned by the direct
helper probe. `usage.prompt_tokens` and `usage.completion_tokens`
come from the pinned local runner.