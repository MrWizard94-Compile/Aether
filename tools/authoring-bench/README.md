# Offline Aether authoring mechanics

From the repository root, with Python 3.9+ and the pinned Rust toolchain:

```sh
cargo build --locked -p aether-cli
python3 tools/authoring-bench/run.py --aether target/debug/aether
```

On Windows, use `python` and `target/debug/aether.exe` if needed. The runner
uses the supplied executable directly, requires no model, network, or Aether
guest grants, runs in disposable directories, and prints one deterministic JSON
report. It never edits the fixture or tracked source.

## What this checks

The same task and fixture exercise three scripted adapters: text read/text
patch; typed inspection/text patch; and typed inspection/validated structural
patch. The intended edit changes the value for mode zero from 1 to 7, not its
look-alike sibling. The independent judge requires both the expected program
result across all three branches and exactly the intended change in canonical
source. Equal output alone is not success. The successful adapters must
produce identical verified AETH bytes.

The negative controls cover a wrong sibling, no edit, a behavior-preserving
collateral edit, invalid source, and a stale edit that may neither overwrite
the newer input nor create output. A separate recovery control re-inspects
the changed source and succeeds without discarding the concurrent change. Two additional fixtures exercise the depth contract. The runner sends the
actual ID two branch levels deep, verifies the intended branch result, and
checks that its identical sibling was untouched. A three-hop program still
checks and can be inspected, but its edit is denied without creating output.
This boundary is reported separately from wrong-target outcomes. The runner
never substitutes a text edit for the structured write.

This is a mechanics self-test, not a model benchmark result. A live comparison
requires independent judging, matched permissions/model/budgets, repetitions,
and separate reporting of unsupported tasks. Do not infer model success rates,
token savings, or cross-language advantage from these scripted outcomes.


## Matched Rust reference (Linux)

With the same built Aether executable, standalone Rust 1.88.0 and a local
C linker, run this separate, offline equivalence check:

```sh
python3 tools/authoring-bench/compare_rust.py \
  --aether target/debug/aether --rustc /path/to/standalone/bin/rustc
```

Use `--linker` if the linker is not `/usr/bin/cc`. Rust uses hand-written
equivalent fixtures, not transpilation from Aether. The runner probes modes 0,
1 and 2 independently in each language for two task families:

- **Branch edit:** intended edit, wrong sibling, no edit, behavior-preserving
  collateral edit, and syntax rejection. The intended result is `[7, 1, 3]`.
  Keeping that vector while changing an unrelated line still fails.
- **Coordinated edit:** change a helper's signature and its caller together.
  The intended result is `[7, 8, 9]`; either half by itself must be rejected
  without an artifact. The verdicts also distinguish a no-op and the wrong
  argument. An additional Aether-only check passes both edits as one typed
  request and verifies the same three inputs.

Only the shared text-edit tasks are compared against Rust. The Aether
structured, stale and depth checks are separate. These are scripted controls,
not model trials. They show the fixtures and judges agree, not which
environment helps a model more.
