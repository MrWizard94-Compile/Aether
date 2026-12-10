# A shared Text line-ending boundary

The signed level example used to carry its own line-ending code. It now
uses the borrowed `text.end_without_one_line_ending` helper before the
existing cut and parse. The helper returns a Text scalar index and drops
at most one terminal LF, plus a CR only when immediately before that LF.
It leaves a bare CR, interior whitespace, and earlier terminal lines
untouched. It does not allocate a fresh Text value or read any host port.

With the product executable identified in the receipt, run from the
checkout root:

```text
python -B docs/research/line-ending-boundary/verify.py REPO CLI NEW_OUTPUT_DIR
```

The independent Python stage-0 runner compares the old and new signed
applications against an external oracle for exact output and exit status.
The normal product build must produce the same bytes as the independent
new artifact. The [receipt](receipt.json) records all 373 matching app cases and both artifact digests. Cross-unit tests exercise 11 boundary cases. The verifier
builds a negative control that stops recognizing CR before LF; that
control must fail the four affected cases.

The [initial verifier diagnostic](initial-framing.stderr.txt) is retained.
It was a test harness mistake, not a failure of the helper. The synthetic
catalog counted UTF-8 bytes, not Text scalars, in an existing test
containing full-width digits. The corrected verifier counts scalars.
No historical project fixture or model result is rewritten. The standalone
structured level-report sample is unchanged.

## Independent C runtime witness

The [C runtime suite](../../../tools/stage0/test_c99_vm.py) imports the real
stdlib helper into a zero-capability, two-unit program. Ten inputs include
an accented scalar, an emoji, full-width digits, a bare CR, and repeated
endings. Catalog framing counts Unicode scalars rather than UTF-8 bytes.
The checked-in Aether seed, executed by the C runtime, must produce the
same artifact bytes as the separate Python stage-0 implementation.
The resulting guest returns zero failures in both VMs; a second guest
with one deliberately wrong expected scalar index returns one failure in
both. The test requires no Rust compiler or Rust VM, and neither guest has
a host grant. Python is used only to orchestrate this test and as a separate
reference, not by the C runtime.

Local Windows build: MSVC 19.51.36260 x64, `/O2 /std:c11 /W4 /WX`, with
`_CRT_SECURE_NO_WARNINGS` for the pre-existing CRT calls. This does not
replace the GitHub C99 compiler lanes.

```text
python -B tools/stage0/test_c99_vm.py --vm PATH_TO_AETHER_VM --require-vm -v
```
