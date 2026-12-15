# Aether standard-library contracts

## Text input boundaries

`text.end_without_one_line_ending` returns a borrowed Text end index for
`cut`. It excludes at most one terminal LF and its immediately preceding
CR, if present. Empty text, a bare CR, and interior line endings are not
trimmed. A repeated final line ending leaves the earlier one in the text.
The helper does not allocate a new string, scan the whole input, normalize
other whitespace, or read from a host port.

The [signed level example](level-adjustment.ae) uses this helper before
parsing. [Cross-unit controls](import_integer_test.ae) check the boundaries
and reject implementations that remove more than one ending.

### Typed signed parsing

[`integer_result.parse_integer`](integer_result.ae) takes borrowed Text and
returns `parsed_integer [valid: Truth, value: Whole]`. It accepts exactly the
existing signed ASCII grammar, including the minimum and maximum Whole,
without trimming input or changing the legacy fallback API. On refusal it
returns a false flag and zero; a real zero has a true flag. Callers must
check validity before using the value. An ordinary successful parse takes
one pass; only the minimum-value/refusal collision needs a second pass.

The [typed integer project](../integer-result.project.json) checks 30 parser
cases and 16 pure level-adjustment cases. The test consumer trims at most
one line ending and applies a valid level in -12 through 12; rejected input
leaves the previous level intact. The existing signed-level executable and
its host interface are unchanged.

## Signed Whole bounds

`whole.clamp_or(value, lower, upper, fallback)` returns the nearest
endpoint for values outside a valid inclusive interval and leaves
in-range values unchanged. A single-point interval always returns that
point; reversed endpoints always return the caller's explicit fallback.
The helper only compares and selects Whole values, so it also accepts
the minimum and maximum signed Whole without an intermediate overflow.
It does not silently swap bounds, and the fallback need not be in range.

[Cross-unit controls](import_whole_test.ae) cover endpoints, reversed
bounds, singletons and min/max arithmetic boundaries.

`whole.abs_or(value, fallback)` returns a representable magnitude or the
caller's unchanged fallback for the minimum signed Whole, whose positive
magnitude cannot fit. Use a negative fallback when it must not overlap a
valid result. The original `whole.abs` is unchanged. The same cross-unit
test verifies ordinary magnitudes, zero, and both signed extremes through
the product and the independent C runtime.

`whole.distance_or(a, b, fallback)` returns the nonnegative distance between two
signed Whole values, regardless of order. If the mathematical distance exceeds
the largest signed Whole, it returns the caller's unchanged fallback without
first performing an overflowing subtraction. Use a negative fallback when it
must be distinct from every valid distance. Use this instead of
`abs(difference a b)` when comparing arbitrary signed positions or counters.
The same cross-unit test verifies that `whole.min` returns the smaller value
(previously it incorrectly selected the larger value), and covers both orders, zero, signed extremes, and
distances immediately below, at, and above the representable limit.

### Checked addition, subtraction, and multiplication

The [checked Whole module](whole_result.ae) provides checked_add,
checked_subtract, and checked_multiply. Each returns checked_whole
[valid: Truth, value: Whole]. A representable result sets valid,
including zero and both signed endpoints. Overflow returns an unset flag
and zero without first performing the unsafe operation or negating the
minimum value. The existing Whole operations and signatures are unchanged.

The [checked Whole project](../whole-result.project.json) exercises 64
arithmetic results and 24 bounded-counter cases. Multiplication checks
sign-specific bounds before evaluating the product. The pure counter example
combines signed parsing, checked addition, and an allowed interval. It
distinguishes malformed input, overflow, and a result outside the allowed
interval, and keeps the original state on refusal. It adds no host I/O or
changes to the signed-level executable.

The [checked division project](../whole-division.project.json) exercises
checked_divmod from the same module. Its whole_divmod record returns
valid, q (quotient), and r (remainder). Division truncates toward zero;
a nonzero remainder has the dividend's sign. A zero divisor or signed
minimum divided by negative one returns valid=false, q=0, r=0 without
evaluating either operator. A legitimate zero quotient is not a refusal.

## Event streams

The [event stream module](event_stream.ae) treats a stream as up to 128
ordered three-byte records: an unsigned opcode and a little-endian unsigned
16-bit operand. It owns framing and order, not application-specific opcode
meaning.

- Counting, range validation, and indexed reads take an explicit fallback
  for invalid input. Ranges are zero-based and half-open.
- Append returns an empty byte value on refusal; a valid append preserves all
  existing bytes and produces at least one record.
- last_opcode_index_or returns the absolute index of the last matching
  opcode in [first, end). A malformed or over-capacity stream, out-of-range
  window, opcode outside 0–255, empty window, or absent opcode returns the
  caller's fallback. Use a negative fallback when it must not overlap a
  valid index. Validation precedes byte-offset arithmetic, and the scan
  reads at most 128 opcode bytes without copying the stream.

The [cross-unit project tests](import_event_stream_test.ae) exercise
boundaries, duplicate matches, and malformed frames. This is a
replay/navigation helper, not an event scheduler or a storage interface.

### Typed event windows

The typed last_match lookup searches a half-open range and returns an
event_match with valid, found, absolute index, and decoded operand. A valid
empty window or missing opcode is a successful search with found unset;
malformed input, invalid bounds, and opcodes outside 0–255 set valid to
false. Both nonmatch forms use index -1 and operand zero, distinct from
a found zero operand. The [lookup project](../event-lookup.project.json)
checks all three outcomes. Existing fallback-based lookup is unchanged.

[The event-window module](event_window.ae) returns a record with a validity
flag and an owned byte payload for the requested half-open frame window.
A valid empty window and a refused window both have an empty payload; the
flag distinguishes them. The input is borrowed and left unchanged. Framing
and cursor bounds are checked before byte offsets are computed.

The same module's `splice` replaces a half-open window with a second framed
stream, leaving the prefix and suffix in order. Both inputs are borrowed. An
empty replacement deletes the window; an empty window inserts at its cursor.
Malformed inputs, invalid windows, and results above 128 frames are refused
with an empty payload and a false validity flag. No partial stream is returned.

The [event-window project](../event-window.project.json) builds a cross-module
consumer that checks exact bytes and validity for 14 window and 22 splice cases.

`splice_two` applies two ordered, non-overlapping ranges against the same
original stream. Two insertions at the same cursor stay in argument order.
Overlapping or out-of-order ranges and malformed streams are refused without
a partial result. Only the final frame count is limited to 128, so a deletion
can compensate for an insertion that would otherwise exceed capacity in an
intermediate stream. The [two-range project](../event-transaction.project.json)
checks 24 examples, including both orders of compensating changes at capacity.

Existing event-stream users need not import this module.
