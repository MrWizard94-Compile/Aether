# Local delivery-fare operand calibration

This is one public, unscored calibration on a two-unit delivery quote.
It is separate from the earlier [thermostat rehearsal](../thermostat-compact-preflight/README.md);
neither of that rehearsal's replies was rerun or rescored. The objective is
to see whether the pinned local runner and model can reach the real writers
with a shared operand format on a different task. This is not a measurement
of the advantage of either writing workflow.

## Prospective protocol

The frozen [protocol](protocol.json) requires the same code, task, slot
schema and resource ceilings in both workflows, semantic first, one reply
each and no retry. Semantic gets only the actual verified static call
mapping in addition to the matched prompt. The model sees no grading
vectors, tests, or chosen answer. Allowed syntax includes incorrect options.
Restricting edits to a call and a final yield makes this a transport and
bounded-workflow check, not a general software-engineering task.

From the checkout root, with the pinned product executable and prior
verified local weights and runner (paths detailed in the scripts):

```text
python -B docs/research/fare-operand-pilot/preflight.py REPO CLI NEW_CONTROLS
python -B docs/research/fare-operand-pilot/live.py STUDY_ROOT REPO CLI NEW_LIVE CONTROLS
```

The first unscored setup failed at compile time because a canonical truth
branch disallows its early yield. The second compiled but its extreme-input
control revealed overflow because the helper added to an unvalidated
distance. The final frozen source checks and bounds the distance before the
helper executes. An off-by-one manual inspection probe selected the
preceding statement and failed closed; the next probe verified the actual
call at line 19. These offline setup events are retained, not counted as
model responses. Two launch attempts also stopped before inference: one on
a control-key typo and one on an obsolete protocol filename used by the
admission log. No model result was omitted or retried.

## Authored controls

Through both Git and Aether's project transaction mechanism, two different
correct edits passed all 90 application and all 35 helper cases per writer.
The two writers produced identical bytes for each edit and the product
artifact matched independent Python stage-0. The unchanged program and both
single-file edits failed. A hardcoded fee passed all 90 app cases but failed
30 of 35 direct helper cases through each writer, proving that application
examples alone would have accepted the wrong reusable implementation.

## Observed local pair

Both replies were valid structured JSON and reached their real writers and
the independent artifact/behavior check. Neither change passed.

| Workflow | Application passed | Helper passed | Prompt + completion tokens | End to end |
| --- | ---: | ---: | ---: | ---: |
| Semantic | 25/90 | 5/35 | 579 + 59 | 43.438 s |
| Text | 25/90 | 0/35 | 515 + 61 | 39.078 s |

The semantic reply retained the old caller fee and rewrote the helper
without doubling it. The text reply changed the caller fee to six but
hardcoded six into the helper instead of using its parameter. Both
reported zero cached prompt tokens. No remote inference or retry took
place; the owned local runner was shut down. Direct results are in
[the outcome ledger](outcomes.json) and [authored controls](controls.json).
The [evidence index](evidence-index.json) inventories the setup and both
replies. The [Git archive](evidence.zip.b64) is a base64-encoded ZIP;
machine-local user directory prefixes are masked in Git copies, with
originals and stored copies hashed separately.

This shows that the new representation cleared the syntax bottleneck on
one different public task. It did not fix either model decision and is
not held-out evidence of a correctness or efficiency gain.
