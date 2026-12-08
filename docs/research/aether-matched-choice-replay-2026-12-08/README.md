# Matched-choice calibration replay

Exploratory local-only replay of the six earlier focused pilot tasks. Do not pool it with that pilot or use it as a held-out result.

| Condition | Passed | Input + output tokens | Median cold elapsed seconds |
| --- | ---: | ---: | ---: |
| line-choice | 2/6 | 2017 | 9.984 |
| focused | 2/6 | 2155 | 10.906 |

| Task | Line choice | Focused |
| --- | --- | --- |
| route-3 | wrong_behavior | wrong_behavior |
| nested-1 | pass | pass |
| nested-2 | wrong_behavior | wrong_behavior |
| nested-3 | wrong_behavior | wrong_behavior |
| route-1 | pass | pass |
| route-2 | wrong_behavior | wrong_behavior |

Both conditions received identical numbered source, the same three enum-constrained selection keys, and the same budgets. The line arm listed candidate line numbers; the focused arm added real AST condition breadcrumbs and used the validated structural writer. Both arm orders occurred three times. The pinned Aether CLI was built from 03838058594fd0847b7a2131878922c404bac2fa, using the original Qwen2.5-Coder-3B-Instruct Q4_K_M and llama.cpp b13075 CPU runtime. The runner froze configuration and allocation, passed 18 authored controls, and rendered and hashed every request/choice mapping before model calls.

Run pilot_choice_replay.py with --repo, --aether, --server, --model, and --out using the exact fingerprints in config.json; the output directory must not exist. The manifest covers each original and published artifact. Only workstation paths are redacted. The first archival export halted because its privacy pattern matched the pattern literal in its own source. That exporter is retained; the corrected exporter scans data and logs, and the Python sources were separately inspected. No model call was rerun. This is a one-assignment replay, not the stronger multi-file baseline in the prospective claim protocol. Any change from the earlier pilot cannot be attributed solely to the enum because prompts changed as well.
