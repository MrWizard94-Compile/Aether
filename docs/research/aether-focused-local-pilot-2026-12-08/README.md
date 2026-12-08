# Focused semantic views: local follow-up, 2026-12-08

**Exploratory workshop-sized comparison.** No API or external inference. The new tasks were not used in the earlier pilot; they are hand-authored variants from two families, not a representative external holdout.

| Arm | Passed | All input tokens | All input + output tokens | Median cold total seconds |
| --- | ---: | ---: | ---: | ---: |
| plain | 0/6 | 1762 | 1894 | 9.157 |
| semantic | 4/6 | 4174 | 4363 | 17.367 |
| focused | 4/6 | 2194 | 2383 | 12.555 |

| Task | First arm | Plain | JSON semantic | Compact semantic |
| --- | --- | --- | --- | --- |
| route-3 | focused | invalid_action | pass | pass |
| nested-1 | semantic | invalid_action | pass | pass |
| nested-2 | semantic | invalid_action | wrong_behavior | wrong_behavior |
| nested-3 | plain | invalid_action | wrong_behavior | wrong_behavior |
| route-1 | focused | invalid_action | pass | pass |
| route-2 | plain | invalid_action | pass | pass |

The machine-readable summary also preserves paired disagreements for all three contrasts.

## Protocol

Every arm saw the same numbered Aether source and edit instruction. The plain arm selected a line; the two semantic arms selected from the same genuine Aether AST statement identifiers and used the same validated write. The compact arm rendered the condition operands and branch breadcrumbs in short lines rather than dumping JSON. All six possible arm orders occurred once, with the same per-task seed and 128-output-token budget across arms. The local CPU runner started a fresh loopback process per attempt with prompt cache off. The candidate judge compiled and ran each valid submission and checked the exact expected canonical edit. It did not receive the arm label. It is a checked programmatic judge, not a third-party audit.

Before trial requests, the runner froze the configuration and allocation and checked 18 scripted intended/no-op/collateral controls. Focused-01 aborted in preflight: a fixture used the reserved weave name encode. It had no model calls. The archive retains its configuration, allocation and exact original generator and runner. Focused-02 renamed the fixture weaves and passed the authored controls but stopped at the first compact render on an unhandled weaves breadcrumb, before model calls. Both setup attempts retain their exact scripts and frozen inputs. Focused-03 fixed breadcrumb rendering before the first model request. Every live attempt, including failures, is retained separately in focused-03.

## Reproduce or audit

Use the pinned Aether CLI at 03838058594fd0847b7a2131878922c404bac2fa, Qwen2.5-Coder-3B-Instruct Q4_K_M (f74adce6aa16316c625447af059dbebe4983757c) and llama.cpp CPU b13075 with the prior pilot's exact binaries. The runner requires an empty output destination. Invoke it through Python with --repo, --aether, --server, --model and --out. The frozen config records their hashes. The archive replaces only workstation-specific paths in runtime/model metadata; it retains original and published digests. Neither timings nor success rates from these six tasks generalize to larger tasks, other models, or unrestricted agents. The compact representation is this harness's view, not a new product tool or a proof of a productivity gain.
