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
the changed source and succeeds without discarding the concurrent change. A second fixture records a current limit:
typed inspection can return an ID for a statement two branches deep, but the
v8 edit path rejects that depth. Within supported one-level choose bodies,
the runner sends the returned statement ID directly. Older
`whenBright`/`whenDim` edit paths still work. The adapter never falls back to
text editing.
The depth refusal is a separate capability observation, not a scored
wrong-target failure.

This is a mechanics self-test, not a model benchmark result. A live comparison
requires independent judging, matched permissions/model/budgets, repetitions,
and separate reporting of unsupported tasks. Do not infer model success rates,
token savings, or cross-language advantage from these scripted outcomes.
