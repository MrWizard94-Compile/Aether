# Local signed-input range change: paired public qualification

Historical measurement on December 9, 2026, using the shipped level-adjustment
example at `ba3314c578e90768cfed43d8e1b751c75bcec7cc`. This is a new public
fixture relative to inventory, not a sealed or randomly sampled task.
Goal: accept -9 through +120 inclusive without admitting malformed input,
preserving success spelling and updating the exact error message. The original
parse-failure sentinel 99 now lands inside the accepted range.

Both arms saw the same complete numbered sources, four editable statement slots
and an explicit grammar. The semantic arm also received the actual bound-call
argument mapping. The text writer used Git apply; the semantic writer used a
digest-bound V2 transaction and checked that it did not overwrite original
sources. There was one model request per arm, fixed semantic first, same
local weights, seed, output cap and deadline, and no repairs. The scoring
cases and authored solutions were not provided to the model.

| Arm | Verified outcome | Full mismatches / 173 | Wrong exit verdict | Prompt + answer tokens | Request to judge (s) |
| --- | --- | ---: | ---: | ---: | ---: |
| semantic | wrong | 7 | 7 | 2056 + 76 | 102.219 |
| text | transport_or_format_failure | not reached | not reached | - + - | 110.000 |

The semantic candidate changed the parser fallback to -999 and updated the
message, but used strict comparisons at the inclusive endpoints. Seven
spellings of -9 and +120 were wrongly rejected. The text request hit the
fixed 110 s client timeout before any HTTP response was captured, so there
is no candidate or model token measurement for that arm. No retry was
allowed. One wrong answer and one timeout do not identify a better workflow.

The restricted independent Python runner compared exact guest status and output
for all 173 inputs; each artifact had to match product build bytes. Both
authored writers passed, with an identical artifact. Independently leaving
just the old sentinel, lower threshold, upper threshold, or error text in
place caused 16, 3, 112, or 33 mismatches respectively; untouched baseline
had 145. The first setup stopped on a Python hashing API compatibility error;
no inference occurred until the corrected preflight succeeded.

Request-to-judge times include writer and scoring but exclude shared setup,
runner startup and the dedicated caller inspection. Local authenticated
loopback only, no paid inference. This does not show a general advantage,
conclusively establish equivalence, or measure productivity.

[Outcomes](live/outcome.json) · [admission and pins](live/admission.json) ·
[authored controls](controls/controls.json) · [full archive index](archive-index.json)
