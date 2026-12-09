# Inclusive bounds: stage-0 and product verification

Historical Windows scope on December 9, 2026, against Aether base
`ecf11de2133a92fe41383cfb30bc7f031c87b351`. The library's
`within_inclusive value lower upper` returns Whole 1 for a value inside
both endpoints, including equality; otherwise 0. Reversed bounds always
return 0. No endpoint arithmetic is used, including at either Whole limit.

The shipped signed-input example uses this helper without changing its
existing -12 through +12 dB contract. It still uses an out-of-range parse
sentinel; the helper does not turn that convention into an error type.
The earlier model experiment remains unchanged and pins the original app.

- Ten cross-unit assertions include inverted bounds, a singleton,
  both endpoints, and both representable Whole extremes.
- The unchanged example matched its previous exact guest exit values
  and output text across the full 173-input public fixture. The new
  product build matched an independent Python stage-0 rebuild byte for
  byte. A strict lower-bound mutation compiled and failed three
  assertions.
- A first Truth-returning source proposal was refused by the product seed
  with AE-SEED-008. The diagnostic did not establish a root cause; the
  accepted Whole-returning helper does not claim a compiler repair.
  [Failed proposal](truth-result-proposal.diff.base64) and
  [captured diagnostic](truth-result-proposal.stderr) remain available.

[Exact before/after receipt](receipt.json) ·
[Verification script](verify-inclusive.py) ·
[Input fixture](../authorability-live-rehearsal/signed-level-2026-12-09/controls/freeze.json)
