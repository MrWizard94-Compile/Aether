# Local prompt-size and structured reply qualification

Historical Windows CPU transport check on December 9, 2026, after the
public signed-input text-arm timeout. This asks a known extraction question
and does not run an editor or behavioral benchmark. It is not evidence of
Aether effectiveness, a retry of the earlier edit, or a measured study budget.

Both views contain the same marked statement and question. The full view also
contains the two real numbered public project sources from the earlier pilot.
All four turns use the same pinned local Granite and runner, same JSON schema,
seed, 64-token output cap, cache disabled, and 160-second socket limit, with
fixed order short/full/full/short. Requests were frozen before inference.
Bodies and failures are preserved; the authenticated local runner was torn down.

| Request | Outcome | Prompt tokens | Reply tokens | Cached prompt tokens | Reply wall seconds |
| --- | --- | ---: | ---: | ---: | ---: |
| short-a | pass | 139 | 35 | 0 | 13.844 |
| full-a | pass | 1709 | 35 | 0 | 73.453 |
| full-b | pass | 1709 | 35 | 0 | 74.750 |
| short-b | pass | 139 | 35 | 0 | 14.000 |

All replies were correct and used the same 35 output tokens. The 139-token
view took 13.844 and 14.000 seconds; the 1,709-token view took 73.453 and
74.750 seconds. Average prompt processing alone increased from about
4.8 to 63.2 seconds. The longer view was not necessary for this extraction;
that does not imply those sources can safely be omitted from a real editing
task. The exact Windows build, CPU and runner configuration are in
[the hardware record](run-hardware.json).

The result measures prompt-size and transport cost only under this simple,
short-answer workload. It does not justify changing the earlier signed-input
deadline after seeing the result. For future comparable runs, freeze input sizes,
maximum generation lengths and deadlines separately, rehearse on an unscored
fixture, and retain deadline failures in the denominator. No paid inference.

[Inputs and settings](freeze.json) · [terminal outcomes](outcome.json) · [archive index](archive-index.json)
