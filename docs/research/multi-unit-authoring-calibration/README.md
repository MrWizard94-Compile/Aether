# Two-unit authoring calibration

This is **scripted calibration**, not a model result or a holdout. It tests
whether two edit paths can hand the same behavior change to an arm-blind
judge without requiring the judge to match an expected solution byte for byte.

The exercise changes a library function to accept an offset and changes its
caller to pass it. A one-sided edit does not compile. The text path uses
Git's ordinary unified-diff checker and writer in a disposable directory,
with explicit LF behavior. The semantic path uses Aether's exact source pins,
byte spans, project transaction plan and verified candidate bundle on the
same starting project. It reads the real returned candidate and confirms
the originals were unchanged. Neither path can direct the grader.

The judge checks candidate paths, limits edits to the two permitted weave
bodies, builds through the product CLI, then copies in a separate entry point
and checks the updated result on four inputs. It accepts either doubling
implementation (multiplication or addition); it rejects a no-op, a buildable
wrong result, a visible-example-only constant, collateral source changes, an
extra file and an incomplete change. The authored reference change also
passes through both writer paths. A receipt records all ten outcomes and the
tested binary and source identities.

Run with Python (no model server):

    python -B calibrate.py /path/to/aether /path/to/source-checkout /new/receipt.json

Baseline: 03838058594fd0847b7a2131878922c404bac2fa. The sample is two units
of a single project, not cross-package semantic authoring; the present CLI
does not offer the same general transaction across workspace packages.
This is not a complete scope parser, patch sandbox, model adapter, seal,
or sample-size lock. In future live trials the separate probe and solution
controls must remain inaccessible to both arms; this intentionally public
fixture cannot be reused as a held-out task.

## Setup failures kept

- Attempt 01: the separate extra-module probe hit
  AE-PROJECT-004 / AE-SEED-017 during its first build, before reaching the
  adapters. The exact probe topology was not diagnosed. The calibrated
  version instead supplies a disposable entry point inside the app unit.
- Attempt 02: the behavior controls completed, but the text writer emitted
  different source bytes with the default Git configuration. The final
  runner sets the same explicit LF settings for patch check and apply,
  and checks byte equality. No model calls were made in either attempt.

See [prospective claim gates](../AUTHORABILITY-CLAIM-GATES.md) for remaining
preregistration and replication requirements.
