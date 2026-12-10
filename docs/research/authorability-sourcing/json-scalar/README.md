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

The CLI used in the original calibration refused a manifest with any
test entry (`AE-RENAME-001`). This was a product restriction, not a model
failure. The original recovery used a disposable manifest without the
test role, verified the excluded test needed no edit, then reattached it
unchanged for the full suite. That workaround cannot qualify tasks that
require test-side edits and must not silently be used in a held-out arm.

The later [product regression](test-role-regression-receipt.json) kept both test
entries in the manifest, included a required edit to a test-only caller,
and passed both tests after materializing the candidate. The
[current rename contract](../../../Current%20state/PROJECT-WEAVE-RENAME.md) binds
test entry builds to the plan without executing tests or granting host
capabilities during planning. The original result and its failure records
are unchanged. The later regression is authored validation, not a model
run, a held-out qualification, or evidence of productivity.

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
