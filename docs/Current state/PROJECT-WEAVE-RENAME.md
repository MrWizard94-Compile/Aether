# Read-only project weave rename plan

`aether project rename-plan` resolves an exact exported weave by its
project-relative library path and spelling. It previews the declaration,
local calls in that library, and qualified calls through imports that
actually bind that library. Identical names in other libraries and Text
literals are not edit targets.

```text
aether project rename-plan arena-inventory.project.json showcases/arena_inventory/stock.ae total combine
```

The JSON includes original and candidate AETH digests, a digest for the
manifest, per-unit before/after SHA-256 digests, and ordered zero-based
UTF-8 byte ranges (exclusive end). Both source snapshots are compiled in
memory through the product seed. Every unit is re-read before emitting the
plan. Re-run the same command with `--expect-plan-sha256 <digest>` to refuse
a stale plan. The command never writes an artifact or edits a source file.

This pilot admits one closed project import graph with up to 32 units,
no test entry, and ordinary exported weaves. It rejects cross-package
imports, tasks, top-level comptime, and names already declared or imported
in the target unit. Only manifest units are read; downstream consumers
outside the project are not searched. Both sides must build, but a build
does not alone prove behavioral equivalence. The acceptance test also
applies the reported spans in a disposable copy and executes the result.
Atomic application of a live multi-file transaction is not available.
