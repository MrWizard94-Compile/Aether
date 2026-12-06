# Aether on Aether: a real guarded edit

Aether should ultimately be its strongest demonstration of AI-native software
engineering. This is one concrete, scripted comparison on the shipped
[`examples/control-flow.ae`](../../examples/control-flow.ae), not an agent
performance experiment.

The prior example emitted `unexpected` for a failed check but still returned
the normal count. The change keeps the successful speech `012` and result 3,
but sets the result to -1 on the failure path. The committed source was
produced from the pinned original via Aether's typed inspection and guarded
`apply-edit`, using the returned statement ID of the fallback `speak`.
No ID or source line number was hard-coded into the edit generator.

## Repeat the comparison

```sh
cargo build --locked -p aether-cli
python3 -B tools/authoring-bench/dogfood.py --aether target/debug/aether
```

On Windows, use `python` and `target/debug/aether.exe`. The tool reconstructs
the actual pre-change source and checks it against its frozen SHA-256 before
running both adapters in temporary directories. The reference outcome is the
reviewed shipped change, not output taken from one of the adapters.

| Observation | Result |
| --- | --- |
| Text read and write vs typed read and guarded structural write | Identical candidate source and exact emitted AETH bytes on this task. |
| Normal runtime | Speaks `012`, then returns 3. |
| Deliberately failing expectation | Speaks `unexpected`, then returns -1. |
| Stale typed packet with an LF-to-CRLF source change | Refused, without touching newer input or creating an output. |
| Behavior-preserving edit to the world name | Runtime checks still passed; the independent source-scope check rejected it. |
| Input exposed for read | Raw source: 367 bytes. Full typed inspection: 10,785 normalized UTF-8 bytes. The structured write packet was 665 bytes. |

For this small change, the full typed view was larger, not smaller. These are
payload measurements, not token, speed, success-rate or model-efficiency
evidence. A carefully written text adapter could also enforce a stale-source
guard; the observation is that the actual guarded Aether command enforced it.

## What this does not demonstrate

This path uses `structure --bootstrap` to get editable IDs. That inspection
still relies on the existing Rust recovery parser. The same single-file
inspection refused `stdlib/import_decimal_test.ae` with `AE-SEED-012` because
the file needs its enclosing project or workspace. No text fallback was
substituted. The next useful improvement is scoped typed inspection that
returns only relevant nodes and can validate targets in an explicit project
context. Recheck this case against that feature rather than comparing a
different task.

The bound Constitution at the time of the change was [v7.5.2 at exact
`087717b0f06d`](https://github.com/MrWizard94-Compile/Agents-Constitution/tree/087717b0f06d01fc41cdf01b18490817964e24f2).
Find the exact integration checks with
`gh run list --repo MrWizard94-Compile/Aether --commit "$(git rev-parse HEAD)"`.
