# Navigate committed Aether source by symbol

Use the first-party routing helper to locate an exact identifier before
opening large source files. It prints bounded JSON with file paths, line
numbers, short excerpts and a commit ID. It does not write files or need an
Aether build, a model, or network access.

```sh
python3 -B tools/source-route.py --hits 4 source_imports compile_modules test_fixed_point_without_external_tool_path guarded_apply_edit_binds_raw_bytes_and_never_overwrites
```

Use the returned commit and line when opening a result. A checkout can have
uncommitted changes, so do not assume those line numbers describe your
working copy. The query uses Git's committed snapshot deliberately: neither
ignored files nor dirty edits enter the output. Up to eight exact ASCII
identifiers and 12 hints per identifier are supported. Source definition and
test hints rank ahead of ordinary references. The inline Rust test label
uses the adjacent `#[test]` attribute; it is not a parser or a proof of
test coverage. Search scope and truncation are reported, including the
underlying per-file match cap. For no match the tool emits the empty query
and exits 1; invalid inputs exit 2 without a report. A lexical reference is
not a semantic dependency and may occur in a comment or string.

## Observed context-size comparison

On the exact reviewed base
[`82c0a40`](https://github.com/MrWizard94-Compile/Aether/commit/82c0a4043f24124b33cc5e8215a84abda559686f),
the command above returned anchors for import routing, the module compiler,
the independent fixed-point test, and the guarded-edit test. The compact
query payload was **1,950 bytes**; opening the same distinct full source
files would expose **732,380 bytes**. These are byte counts, not a measure
of model tokens, latency, search recall or resulting task quality. The
denominator is the exact full files referred to by returned rows, counted
once each. The underlying code remains authoritative.

`python3 -B tools/test-source-route.py` checks real anchors, repeat output,
output bounds, and refusal to read dirty or untracked source in a disposable
Git fixture.


Aether itself is the proving ground for Aether's authoring tools. Use this
query to find the compiler, runner and tests for a real change, then apply
and verify the change with the actual product entry points. Keep the
text-only workflow as a comparison. A smaller lookup payload is useful
evidence about navigation, not proof that an agent finishes more tasks.
