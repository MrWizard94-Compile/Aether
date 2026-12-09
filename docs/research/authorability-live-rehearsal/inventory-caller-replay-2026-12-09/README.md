# Inventory caller mapping: targeted public replay

Historical local Granite 3.3 8B Q4_K_M qualification on December 9, 2026.
This repeats the exposed inventory fixture at Aether 046acab, not a new
task or a held-out comparison. The task changes both the helper arithmetic
and the argument order in its caller, preserving malformed input.

The text request was byte-identical to the previous pilot. The semantic
request retained the same numbered source, anchor choices and stock projection.
It added the verified baseline caller-to-parameter mapping and updated the
provenance note. The mapping describes the old call, not the answer.
Both arms retained the same seed, model, output cap and scorer. This replay
ran text then semantic; the earlier pilot ran semantic then text. The same
real Git and project transaction writers were used, with no retries or repairs.

| Replay arm | Verified outcome | App cases wrong | Helper failures | Prompt + output tokens | Request through judge (s) |
| --- | --- | ---: | ---: | ---: | ---: |
| text | wrong | 90 | 0 | 864 + 39 | 42.313 |
| semantic | wrong | 90 | 0 | 1024 + 39 | 51.141 |

Both arms in the earlier pilot were wrong / wrong.
The real caller inspection took 0.735 s separately and is not included
in request-through-judge time. Runner startup and shared preparation are also
excluded. The oracle checks all 100 digit pairs, six malformed inputs,
and six direct helper cases, with byte parity between product compilation and
independent execution setup. Both authored writers passed on these exact sources;
baseline and both one-file-only alternatives were rejected in the earlier controls.

Limitations: one exposed fixture, one reply per arm, no estimate of uncertainty,
and no productivity, broad efficacy, or underlying intelligence claim. The next
qualification needs a different behavioral family, followed by sealed independent
task clusters before testing for professional claims.

Inference ran locally with no paid inference; the authenticated loopback
runner was torn down. [Exact outcomes](live/outcome.json),
[matched inputs and pins](live/live-admission.json),
[prior controls](prior/authored-controls.json), and the
[archive index](archive-index.json) preserve all replay attempts.
