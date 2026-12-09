# Bound call inspection on the shipped level-adjustment project

Historical Windows verification on December 9, 2026, source base
`a98510e761d032cfe9776fda29943035be2d1c1f`. This records the actual
CLI result for the closed standard-library level-adjustment example,
not a new model trial.

```text
aether project inspect-call stdlib/level-adjustment.project.json --line 26
aether project build stdlib/level-adjustment.project.json --output level.aeth
cargo test --offline -p aether-cli --test authoring_journey
cargo clippy --offline -p aether-core -p aether-cli --all-targets -- -D warnings
```

The report distinguishes the borrowed Text name from the owned Whole
literal and identifies the result binding. The executable digest matched
the normal build. Existing inventory v1 JSON matched the previous
pinned inspector byte for byte. The four CLI journey tests passed:
the signed literal and CRLF variant stays mapped, unsupported borrow
or extra argument spellings fail closed, and previous ambiguity, stale
lock, and guarded writer cases continue to pass. No guest input was opened
and no model response was collected. See [report](bound-call.json) and
[build identity](receipt.json).
