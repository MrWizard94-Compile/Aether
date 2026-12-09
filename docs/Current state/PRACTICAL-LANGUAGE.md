# Practical language: signed input and real application composition

Aether's local level-setting validator reads one signed integer from
`adjustment.txt` under an explicit read grant, validates the allowed -12 to
+12 dB range, and reports acceptance or rejection. This is a configuration
validator, not an audio processor. The application and imported library are
both written in Aether; the product seed compiles the multi-unit project.

From the repository root on Linux/macOS (use `aether.exe` on Windows):

```sh
work=$(mktemp -d)
printf '%s\n' '-6' > "$work/adjustment.txt"
aether project build stdlib/level-adjustment.project.json --output "$work/level-adjustment.aeth"
aether run "$work/level-adjustment.aeth" --grant-read "$work"
python -B tools/test-practical-language.py --aether target/debug/aether
```

The file can omit its line ending or end in one LF or CRLF. Extra lines,
whitespace, non-ASCII digits, and values outside the range are rejected.
The guest Whole result is 0 for acceptance and 1 for validation failure;
current `aether run` prints this result rather than using it as the operating
system exit code. Denying file access is a host error, not a validation
result. The program requests no write, environment, or network access.

## Reusable integer parsing

`parse_ascii_integer_or [borrow value: Text, fallback: Whole] -> Whole`
accepts 1–19 ASCII digits and one optional leading `+` or `-`. Leading
zeros are allowed within the digit cap. It checks each multiply/subtract
before executing it, using negative accumulation to represent the full
signed Whole range, including -9223372036854775808. It scans no more than
20 positions after the initial sign probe. It returns the caller's fallback
on malformed input or overflow; the caller must use a value outside its
domain if it needs to distinguish malformed input from the same valid
integer. The example uses 99 because its allowed range excludes it.
The fixed-width unsigned decoder keeps its existing contract.

## Module/host integration

This application found an actual compiler composition gap: project
elaboration placed imported library weaves before the entry's host
declarations, producing an invalid artifact even though a file with
the host declarations before ordinary weaves worked. The seed now places
the entry's existing leading host prelude before imported weaves and
leaves a late host declaration invalid. Imported library host
declarations remain prohibited. This does not expose a new host service,
change the grant model, claim general foreign declaration support, or
extend the independent Python runner to execute host capabilities.

The product test covers positive, zero and negative input, newline
handling, range failures, overflow, denied grants and no artifact for a
host declaration after an ordinary weave. A pure cross-unit suite also
runs the signed parser in the independent stage-0 module path.

The signed-input example uses the reusable `within_inclusive` Whole helper
to test its existing -12 through +12 dB interval. The helper returns 1
between the endpoints, inclusive, and 0 outside or for reversed bounds; it does not
perform arithmetic on the endpoints. Parsing still uses a fallback
outside that range. See the [dated verification](../research/inclusive-bounds/README.md).
