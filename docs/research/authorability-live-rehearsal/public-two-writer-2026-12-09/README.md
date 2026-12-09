# Live two-writer calibration

A pinned local Granite 3.3 8B instance read both units of one public fixture,
then proposed two numeric operands. Both labels used the same three model
actions and the same prompt. The controller mechanically translated the
proposals into a Git diff or a preimage-bound Aether workspace packet.
There was no fallback, manual correction, or repair turn.

| Writer | Model calls | Prompt + generated tokens | Checks |
| --- | ---: | ---: | --- |
| Git apply | 3 | 818 + 119 | Both passed |
| Aether workspace edit-lines | 3 | 818 + 119 | Both passed |

Both writers produced byte-identical source units and artifacts. A separate
fixed scorer executed the normal app (43) and a separately compiled app
with an independently chosen argument (29). A known correct edit passed
both; the unchanged app failed both; the partial edit passed the probe
but failed normal behavior. The unauthenticated control returned 401;
inference stayed on the user's local computer.

The [archive index](archive-index.json) lists every raw file and every
published representation. Published evidence includes all six model
requests and responses, timings, pins, writer inputs, candidate bundle,
and all compiler/behavior logs. The complete raw archive has the additional
regenerated fixture copies and binary artifacts. Path prefixes and
ephemeral directory names are redacted, line endings normalized, and no
runner credential is retained. The exact Git diff is stored as base64 to
preserve patch context whitespace without tripping repository whitespace checks.

**Scope:** The requested numbers were explicit, the proposal format was
bounded, the controller did the translation, and both workflows got the
same model prompt in fixed order. The semantic arm exercised the real
writer through host-supplied inspected preimages, not model-selected
semantic targeting. This verifies end-to-end plumbing for a model-supplied
change. It is not free-form authoring, evidence of greater productivity,
or admission to the held-out study.
