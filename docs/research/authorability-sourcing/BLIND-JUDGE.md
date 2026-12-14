# Blind judge rehearsal for closed Aether projects

**Authored controls only.** The judge executes local product checks under
an opaque candidate ID. It receives no trial arm or model fields and cannot
see the episode-to-arm mapping. This is not a registered study, a model
trial, or proof of OS-level isolation.

A trusted controller supplies a byte-pinned recipe: the exact CLI digest,
a fixed phase timeout, the immutable public project, allowed edit paths,
public test roles, and a separate hidden source set. The candidate provides
a complete source snapshot. Invalid metadata and unsafe paths are refused;
a missing or extra source, or a change outside the allowed scope, is
classified without executing it. The model must not receive the recipe,
hidden tests, private logs, or the arm mapping during the study.

Each phase uses a new temporary directory and the same pinned executable.
The judge supplies no host grants, passes only a minimal environment, and
runs build, public tests, and hidden tests in order. It places all executed
phases' raw stdout and stderr in a new private directory, including
partial timeout output, and binds those logs to the receipt with hashes.
One fixed, compiled fixture admits two distinct correct implementations and
rejects unchanged work, a public failure, a hidden behavior failure, and
a collateral edit. The test is public and ineligible for held-out scoring.

An unclassified compiler or output failure is not silently counted as a
wrong-behavior result. In one authored setup, a deliberately undefined
value in a test-only reachable library did not cause the main build to
fail; the public test compile then returned AE-SEED-008 before a test
summary. The [captured output](blind-judge-setup-failure.json) preserves
that initial mistaken expectation, exact refusal text, and corrected
classification. These are process controls, not model outputs.

The judge is not a controller: before live use, separately enforce
provider/judge directory isolation, preregister compiler-failure and outage
classification, and join opaque receipts to trial IDs only after scoring.
The v2 paired ledger can preserve a timeout or runtime failure with both
candidate and receipt pins, or record a pre-judge outage without either.
Bind each graded result to its opaque receipt, exact candidate and recipe
pins, and unchanged raw process logs in a private digest-keyed archive:
\`<receipt-sha256>/receipt.json\` and the matching \`<phase>.stdout\` and
\`<phase>.stderr\`. Outcome accounting distinguishes judge receipts from
unjudged episodes and never drops either from the denominator.

An optional byte audit extends v2 reconciliation to **every** scheduled
attempt, including pre-judge outages. Pass both --receipt-archive and
--trace-archive to tools/authorability_paired_counts.py. Each ledger trace
pin looks up a private <trace-sha256>/trace.json and transcript.bin.
The schema aether.authorability-attempt-trace/v1 binds the exact preview
digest, the complete ledger row except its trace pin, and the raw
transcript byte count (at most 128 MiB) and SHA-256. The controller is
responsible for capturing raw inputs, responses, errors and partial output.
The audit refuses missing, altered or misattributed traces and emits the
distinct paired-counts/v3 schema, with the same counts as v2 on valid input.

The bridge does not orchestrate inference, prove filesystem isolation,
certify that a controller captured all activity, authenticate counters or
score arbitrary workspaces. Keep the recipes and raw logs private until
release is safe for the full study.

Run from the repository root with any already built and trusted local CLI:

    # Set AETHER_BLIND_JUDGE_CLI to the path to the local Aether binary.
    python -B tools/test-authorability-blind-judge.py -v

The optional actual product control is skipped unless that variable is set.
