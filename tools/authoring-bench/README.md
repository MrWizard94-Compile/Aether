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
equivalent seed fixtures, not transpilation from Aether. The runner expands
these to six fixed variants across **two** task families:

- **Branch edit:** change the zero or one branch, with equal or distinct
  sibling values and a third fallback. Five controls cover the requested
  edit, wrong sibling, no-op, behavior-preserving collateral and syntax
  rejection.
- **Coordinated edit:** change a helper's signature and its caller together.
  The helper cases cover addition, multiplication, and subtraction with
  signed results. Five controls cover the requested edit, either half alone,
  no-op, and the wrong argument.

Each control tests modes 0, 1 and 2 in both languages when the program is
valid. A rejected build must not write an artifact. The report distinguishes
30 paired controls from six Aether structured-writer preflights. The latter
prove the actual returned IDs or declarations can perform all intended
edits. The corpus digest covers task identity, inputs, instructions, the
source pairs, expected results and case order. Expected vectors are declared
independently of source construction.

The Rust reference applies only to the shared text-edit tasks. Aether's other
structural, stale and depth checks remain separate. Numbers, branches and
operators are useful variations, not six independent task families. These
are scripted controls for the fixtures and judges, not model performance or
token savings.


## Actual Aether change

Run `python3 -B tools/authoring-bench/dogfood.py --aether target/debug/aether`
to reproduce the reviewed real source change in [control-flow.ae](../../examples/control-flow.ae).
See the [evidence and observed limits](../../docs/Current%20state/SELF-DEMONSTRATION-CONTROL-FLOW.md).
