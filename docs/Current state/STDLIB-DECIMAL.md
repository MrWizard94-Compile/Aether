# Fixed-width ASCII decimal fields

`stdlib/text.ae` exports `parse_ascii_decimal [borrow value: Text, width: Whole] -> Whole`.
It is a pure decoder for journal counters, identifiers and other fixed-width
unsigned fields. A successful call returns a nonnegative Whole. All rejected
inputs return `-1`; the caller can distinguish that from valid zero. It does
not clamp overflow, skip whitespace, accept signs, accept Unicode digits, or
decode prefixes of longer fields.

| Input | Width | Result |
| --- | ---: | ---: |
| `"0042"` | 4 | 42 |
| `"0042"` | 3 | -1 |
| `"１２"` | 2 | -1 |
| `"9223372036854775807"` | 19 | 9223372036854775807 |
| `"9223372036854775808"` | 19 | -1 |

The width must be 1–19. The decoder probes the scalar immediately after the
field, then examines at most 19 candidate ASCII digits. A missing scalar inside
the field is invalid. It recognizes only scalar values 48–57; leading zeroes
remain significant for width even though the result is an integer. Before
each multiply-add it checks that the accumulated prefix is below
922337203685477580, or equals it and the last digit is at most seven. An invalid
field cannot reach an overflowing multiply-add.

The registered cross-unit test imports `text.ae` from the actual stdlib
project and checks values, invalid widths, non-ASCII input and both overflow
guards. Run it with the product CLI:

```sh
aether project test stdlib/aether.project.json
```

This implementation generalizes the validation pattern in Atlas's fixed-width
journal. Atlas's separately rooted, locked workspace still uses its own
four-digit helpers. Direct adoption needs a permitted local package inside the
Atlas workspace and refreshed project/workspace locks; this change does not
copy the library into that workspace or relax its path confinement. No language,
bytecode, capability, or host-interface changes are required.


The independent stage-0 suite also frames these exact source units as a
module catalog and runs the same consumer without the production Rust host.
Both routes must report zero failing cases. The independent route is a
test of this primitive subset, not proof that it replaces the whole project
toolchain.
