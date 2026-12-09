# Compact thermostat edit: two-unit public calibration

This is a public, purposely small application task, not part of a holdout.
Preserve the text input contract and enable cooling at or above the target,
raising the default setpoint from 21 to 23 without baking that value into
the reusable policy. The same narrow two-line edit scope is used for
both workflows. The application uses the existing ASCII signed parser;
this fixture does not exercise devices or change production programs.

[Prospective budget](prospective-budget.json) fixes text-first order,
one completion per workflow, no fallback or retry, a common 896-token
prompt ceiling and a 128-token completion ceiling. Both arms get the
full relevant caller and policy, with the parser implementation excluded
equally. The semantic workflow gets the bounded compiled call mapping
as additional evidence. The text adapter uses Git apply, and the
semantic adapter uses the guarded V2 project transaction. The shared
adapter grammar limits both to the declared statement forms, so the
experiment cannot speak to unrestricted edits.

The offline judge compares product build bytes against the independent
Python stage-0 compiler, tests 165 complete application inputs, then calls
the policy directly for 25 reading/target pairs. The direct calls make
a hard-coded-default solution fail despite passing all application tests.
Two different authored solutions pass through both actual writers and
match byte-for-byte within each solution. The unchanged baseline and
both partial edits fail. The helper contract for this task is bounded to
setpoints 5–40; this does not establish any other threshold behavior.

The [preflight](preflight.py) and [local controller](live.py) use only
bounded local subprocesses and the pinned loopback model. See the archive
for original scope refusals and changed fixtures before the model step.

## Live results

| Workflow | Prompt + answer tokens | Model round trip | Writer / judge |
| --- | ---: | ---: | --- |
| Text | 394 + 50 | 27.781 s | Not reached |
| Semantic | 458 + 96 | 43.157 s | Not reached |

Both responses fit the frozen token/time caps with zero cached tokens;
neither was a valid candidate. The text response gave a correct caller
line and returned prose-like tokens after the comparison template. The
semantic response embedded JSON strings in both statement fields and
reused the typed observation instead of emitting source. The shared
adapter refused both on the same syntax rules, with no partial saves,
manual repair or retries. They both count as unsuccessful assigned
attempts with no behavioral score, not as compile or correctness failures.
This establishes feasibility of compact prompt transport on one fixture,
not equivalent editing effectiveness or a speed comparison.

The [admission receipt](admission.json), [authored controls](controls.json),
[model outcomes](outcomes.json), [setups](setup-observations.json) and
[archive index](archive-index.json) preserve the exact inputs and results.
Every captured file is indexed with the original SHA-256. Git payloads
are deduplicated by hash and base64-encoded; local workspace paths are
redacted only in published copies, with explicit redaction flags.
No paid or nonlocal model was used.

The next public calibration should use distinct code and prospectively
test a shared structured edit interface that makes statements
unambiguous, rather than repair or rescore these responses. A
pre-admitted selector, operation enum and operands may change task
difficulty, so that result needs its own interpretation.
