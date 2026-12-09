# Cross-package Ledger budget calibration

Status: authored setup control, **not** a model trial or a sealed study task.

This disposable fixture uses the real Ledger core digest and
engine pipeline from the pinned Aether revision. It asks for a bounded
variant of the three-event integrity fold across the two packages:
a negative budget returns `-1`; otherwise clamp every event to the
symmetric budget before folding. The existing unbounded preview must not
change. The Python oracle implements the arithmetic separately from
both Aether proposals. Neither the shipped Ledger nor its policy is changed.

The [driver](ledger_budget_controls.py) runs the checked-in seed and the
independent Stage 0 primitive verifier/interpreter without a Rust host.
The [receipt](receipt.json) records source and catalog hashes, diagnostics,
and the six authored controls. Both intended implementations satisfy all
27 checks across nine input tuples and emit different artifacts, proving
the judge accepts behavior rather than a prescribed output binary. The
unchanged candidate satisfies 12 checks, core-only 21, and a version that
also changes the preview 18. Caller-only is rejected with AE-SEED-017.
These checks concern the framed reachable package graph, not a full
workspace-lock or writer audit.

The [failed setups](setup-failures.json) retain the first expected-count
mistake, the branch-local draft refused by the independent verifier, and
the wrong expectation about the unresolved-call diagnostic. These are
harness observations, not model outcomes. The branch-local draft was
not reclassified as a product defect; the product CLI was not tested.
Its staged comparison would have to retain the same source and verifier
capabilities. All attempted draft scripts can be reconstructed by applying
their recorded patches to the final script.

From the repository root, with the pinned Git object available:

    python -B docs/research/cross-package-ledger-calibration/ledger_budget_controls.py . NEW_RECEIPT.json

Do not include this public fixture in a held-out set. The structural
workspace writer still requires an independent acceptance test for this
change shape. Closed-project rename support does not establish
cross-package transaction support.
