# Project-aware imported-call inspection

The public [inventory model test](../authorability-live-rehearsal/inventory-behavior-2026-12-09/README.md)
showed both workflows changing a helper and missing its caller. At that time the
standalone inspector could not inspect the importing main in its real context.

The project inspector now sees the real caller without a wrapper. On the shipped
inventory application, [the report](inventory-call.json) identifies
`stock.total` in its declared library and reports positions 1 and 2 as
`left` → `left` and `right` → `right`. The normal product build emits the
same `artifactSha256` independently observed in [the receipt](receipt.json).
The integration test also edits a disposable CRLF copy, confirms correct mapping
after the arguments are swapped, and confirms raw source and snapshot digests
change. It rejects duplicate static call edges, stale pins and non-call lines.
No guest code was run by inspection, no original source was changed, and no
model was used in this check. This does not retest the earlier model outcome.

The [command contract](../../Current%20state/PROJECT-WEAVE-RENAME.md)
describes the supported scope.

    aether project inspect-call arena-inventory.project.json --line 21
    aether project build arena-inventory.project.json --output NEW_OUTPUT.aeth
    cargo test --offline -p aether-cli --test authoring_journey

The inspected values are `arguments[].position`, `arguments[].argument`,
`arguments[].parameter` and `artifactSha256`. The hardware and build
identifiers are in the receipt. The report verifies a unique static edge
from main, not a dynamic trace or a bytecode-to-source map.