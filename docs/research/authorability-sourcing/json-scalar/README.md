# Public JSON scalar writer calibration

This is an **authored control**, not a model run, a held-out intake item, or
evidence that one workflow improves software-engineering productivity.
The baseline is the shipped Layer 2 standard-library project at Git commit
`d7413555d64493d0432a169b64dd6baf9b740648`. Only disposable copies add a
stable text diagnostic.

The task renames the exported scalar scanner and two call sites, one in its
declaring module and one in the canonicalizer. A global match also renames
a diagnostic, and a candidate missing the cross-module caller cannot build.
The [receipt](fixture-receipt.json) records the actual Git and Aether
candidate hashes and answers in the complete original validation manifest.

The semantic writer refuses an input manifest with even one test entry
(`AE-RENAME-001`). This was a real product restriction, not a model
failure. The recovery runs semantic analysis on a disposable manifest
without the test role, verifies the excluded test does not contain a
required change, then reattaches it unchanged for the original full suite.
This workaround does not support tasks that must change test-side
references, cannot qualify the as-shipped workflow, and must not silently
be used in a held-out arm. Future support needs a bounded all-entry
snapshot and per-entry verified build results; it must not execute
project code or grant host capabilities at plan time.

The [setup failures](setup-failures.json) retain the actual three failure
traces, only redacting the workstation prefix. Each script is recoverable
byte-for-byte from the final runner and its recorded rollback operations;
the verifier checks all three SHA-256 values. The second ran the suite against the
wrong manifest; the third compared the candidate's bounded file list to
the full workspace before reattaching tests. These are harness mistakes,
not additional product limitations.

To reproduce with the recorded CLI, run:

    python -B json_scalar_preflight.py REPO AETHER_EXE NEW_RECEIPT.json
    python -B verify_receipt.py
