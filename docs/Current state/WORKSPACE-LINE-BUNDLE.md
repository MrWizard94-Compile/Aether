# Guarded workspace line bundles

`aether workspace edit-lines <workspace.json> <packet.json> --output-new <candidate.json>`
produces one bounded JSON candidate without altering a source file or a lock.
Use `workspace source-line` on an existing **locked** workspace to obtain
each complete `aether.workspace-source-line/v1` proof. Pass a packet
with schema `aether.workspace-edit-lines/v1` and an `edits` array. Each
row has `inspected` (the exact unmodified proof) and `replacement` (one
original-indentation line without a newline). Use numbered source for an
export header; a weave/statement selector addresses body lines only.

The operation supports up to eight line replacements in declared library
units and up to eight affected package main entries. It rejects stale
identity/offset data, duplicate edits from local/qualified aliases, nonlibrary
units, and candidate catalogs rejected by the product compiler. It compiles
the owner and each package declaring an affected dependency, including consumers
outside the package used to produce the line proof. Replacements to one physical
unit are applied to each matching catalog spelling, using offsets in the original bytes.

Output schema `aether.workspace-line-bundle/v1` contains the workspace
manifest hash, sorted candidate units with exact before/after source hashes
and complete candidate text, and sorted package entries with before/after
verified AETH hashes. A passing bundle proves compile-time acceptance only.
The compiler checks each selected main and the sources that main reaches.
A library not reached by those mains is not proven compilation-checked.
The tool does not run tests, execute guests, check behavioral equivalence, update
files or locks, or provide atomic multi-file installation, crash durability,
or an AST-aware rename. The new target must be a trusted .json path on a
filesystem supporting the guarded writer; an existing output is never replaced.
The final locked-input recheck detects observed drift, not arbitrary concurrent
filesystem mutations.

Offline acceptance: `python -B tools/test-workspace-edit-lines.py <aether-cli>`.
This uses two coordinated library edits, four package mains, an out-of-view
consumer rejection, and a separately locked and materialized reference.

## Opt-in validation of edited library bodies

For conservative validation of an otherwise unused library, set the packet
schema to `aether.workspace-edit-lines/v2`. The product seed checks each
edited library body independently before it builds the affected mains. A
successful response identifies itself as `aether.workspace-line-bundle/v2`.
The other request and response fields are unchanged.

This mode supports only edited libraries whose candidate source has no imports.
It refuses imports rather than treating surface validation as full compilation.
Use v1 for existing import-bearing edits and validate those separately. This
does not run project tests or validate unchanged unused libraries. It never
writes source or locks.

## Opt-in validation of edited libraries with imports

The `aether.workspace-edit-lines/v3` packet also validates edited libraries
that import other units. It applies the coordinated edits to the owner's
captured, lock-verified catalog and uses the product seed to compile a
synthetic entry importing the library. The probe keeps the existing unit
identities and declared package scope. It is separate from compiling the
actual affected package mains; their reported artifact hashes do not include
the probe. The output identifies itself as `aether.workspace-line-bundle/v3`.

The original source and lock files remain untouched. This does not run
project tests or validate unrelated unused libraries. If the edited library
or its transitive imports cannot be compiled under the owner's catalog
and existing bounds, no candidate bundle is emitted. v1 and v2 remain
available with their existing policies.
