# Shared structured operands: offline research qualification

The [public thermostat rehearsal](../thermostat-compact-preflight/README.md)
got two responses within budget but both failed the shared statement format.
This change tests a new common response interface, without changing or
rescoring either historical attempt.

[The offline codec](../../../tools/authorability_operand_codec.py) receives a
bounded JSON response with the exact declared slots. Each slot contains a
named operation and ordered, typed operands. The same contract and renderer
must be used on both sides. Fixture authors supply the allowed syntax;
model responses provide no paths, templates, or free-form source. The codec
does not verify semantics, guess missing fields, correct a decision, or
choose a writer. It rejects duplicate and unknown fields, non-integer numeric
types, out-of-range integers, and inadmissible names. JSON Schema is a
transport hint; the host validates the full contract independently.

## Checks

From the repository root, using Python 3.10 or later:

```text
python -B tools/test-authorability-operand-codec.py -v
python -B tools/test-authorability-model-port.py
python -B docs/research/structured-operand-qualification/offline.py REPO PINNED_CLI NEW_OUTPUT_DIRECTORY
```

The offline journey deliberately reuses an already exposed fixture. It maps
two authored correct alternatives and one superficially correct hardcoded
answer through the same decoder and then through actual Git patch and Aether
transaction writers. The independent Python stage-0 artifact must match the
normal product artifact byte for byte. Both arms must pass the two authored
correct answers. The hardcoded answer must still build and pass all 165
application examples, but fail the scoped checks of the reusable helper.
This verifies that the codec does not turn a valid format into a correct
answer by construction. The structural writer receives no test outcomes.

The two correct alternatives passed all 165 application and all 25 helper
cases through each writer. The hardcoded control passed 165/165 application
cases but failed 6/25 helper cases through each writer. See the
[results](controls.json) and [digest index](evidence-index.json).
The [Git evidence archive](evidence.zip.b64) is base64-encoded ZIP data with
machine-local study paths redacted in six of the 118 files. The digest index
separately identifies the exact originals and the stored copies.

## Scope

This is offline interface evidence, not live grammar-compatibility evidence
or a gain in task effectiveness. No model is called. A new live calibration
needs a distinct fixture and parity in arm schema, instructions, budgets,
and the permitted edit surface. Fixture authors must document how restricting
the edit surface changes the tested task. An enum admitting only the correct
answer is not a valid task. Do not carry these authored results into
held-out analysis.
