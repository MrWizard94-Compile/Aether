# Aether standard-library contracts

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
