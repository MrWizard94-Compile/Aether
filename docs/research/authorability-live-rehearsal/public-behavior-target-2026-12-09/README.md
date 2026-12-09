# Local behavior and source-target rehearsal

This is an exploratory rehearsal on exposed source, not a held-out effectiveness result. Both tasks reuse the same source and differ only in behavioral targets, so they are not independent samples. The order is semantic/text for A and text/semantic for B. The model reads both units, infers the required operands from two requested behaviors, and selects their physical line numbers. The schema constrains the answer shape, not the target lines or operands. Each arm gets three actions, up to 96 completion tokens and 60 seconds per response, with no corrective retries. The controller routes valid choices mechanically to Git or Aether; there is no unrestricted patch authoring. The oracle checks the built program and calls delta at a different input than the task example. All model calls stayed on authenticated loopback; no API spend.

| Task | Writer | Outcome | Prompt tokens | Completion tokens | Recorded proposal |
| --- | --- | --- | ---: | ---: | --- |
| A | semantic | wrong_behavior | 923 | 138 | {'Ops': 14, 'Pipe': 25} |
| A | text | wrong_behavior | 923 | 138 | {'Ops': 14, 'Pipe': 25} |
| B | semantic | invalid_target | 923 | 140 | {'op': 'edit', 'ops_add': 11, 'ops_line': 4, 'pipe_arg': 32, 'pipe_line': 5} |
| B | text | invalid_target | 923 | 140 | {'op': 'edit', 'ops_add': 11, 'ops_line': 4, 'pipe_arg': 32, 'pipe_line': 5} |

A reached both writers. They produced identical incorrect sources and binaries: both applications returned 39 instead of 49, and the alternate input returned 18 instead of 31. B stopped before either writer: both arms selected physical line 5 for the call on line 6. All four scored episodes therefore failed, identically within each task; each pair also used the same token count. No fallback or repair occurred.

The [archive index](archive-index.json) links raw and public representation hashes.

The initial A calibration was stopped before inference: the authored entry operand already matched the baseline, so an intended partial negative passed both checks. The original controls and failure are retained under setup-rejected. Before any inference we changed the required entry result, rechecked exact pass/fail vectors, then froze both actual tasks. The final controls reject unchanged behavior and the one-file edit, accepting the authored two-file alternative. Actual exchanges and phase receipts are included. The index records originals by digest, including regenerated project files and binaries not duplicated in Git. Profile and ephemeral paths are redacted; diff bytes are preserved as base64 after newline normalization.

These runs cannot establish a workflow advantage: same exposed source, shared navigation and constrained edits, two target variants, same model, no independent held-out sampling.
