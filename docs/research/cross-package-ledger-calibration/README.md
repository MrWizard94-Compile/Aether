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

## Windows product comparison

The [product differential](ledger_product_differential.py) built a disposable
three-package workspace with the exact CLI hash in the [receipt](product-differential.json).
The unchanged and both valid candidates match the independent Stage 0
artifact hashes and check counts. This comparison used unlocked manifests;
it proves workspace-build parity for these inputs, not lock refresh or a
workspace transaction writer.

The first branch-local draft was also rejected by the product workspace
build: `AE-SEED-002`, control-flow paths disagree at artifact byte 110.
A [minimal source](branch-local-minimal.ae) and [negative receipt](minimal-probe.json)
show the narrower issue. Standalone product and bootstrap report the
root-only `bind` rule at line 6, column 5. The equivalent closed project
rejects the source too, but surfaces a verifier-level diagnostic and emits
no artifact. This is a diagnostic parity gap, not an acceptance bypass or
behavioral difference. Keep any follow-up on the seed-owned module path.

The first Windows replay attempt stopped at source reconstruction because
checkout line endings differed from the archived bytes. The final driver
normalizes the base to LF and disables Git line-ending conversion for patch
reconstruction, then requires the original draft digest before compilation.
No model was run in these setup checks.

    python -B docs/research/cross-package-ledger-calibration/ledger_product_differential.py . PINNED_AETHER_EXE NEW_RESULT_DIRECTORY

## Shipped countercontrol: do not reject all branch-local bindings

The [Gate Drill terminal receipt](gate-drill-terminal-bind-receipt.json)
is a positive product control. Its shipped `decode_view` binds five locals
inside a conditional that returns from that branch. The real console
project builds with the same seed path and, for the caller-granted `@eess`
command tape, returns the winning state, a `FRAME1` board, and guest zero.
The smoke run without a grant correctly failed. `project test` was also
tried, but this console manifest declares no test unit; the granted program
run is the relevant observed acceptance, not a passing `project test`.

This distinguishes the Ledger draft's continuation join from a branch
that terminates. A blanket indentation-based `bind` ban on the product
module path would break an already working application. Preserve both the
negative Ledger case and the positive terminal case before changing the
seed. The supported matrix and desired diagnostic are narrower than a
promise of full bootstrap compatibility.
