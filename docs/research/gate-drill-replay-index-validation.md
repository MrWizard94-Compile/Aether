# Gate Drill replay lookup verification

The latest-direction lookup searches the tape only up to the tick returned
by a fresh replay. Its eleven assertions cover a win, repeated movements,
terminal suffix exclusion, wall bump, a pit loss, empty/malformed tapes,
invalid opcode and operand, and an out-of-range direction. The pre-existing
acceptance output and guest result remain unchanged. No inference ran.

Both the normal product path and the independent Python runner with no Rust
tools on PATH compiled and executed the headless project. Both produced the
same 6,027-byte AETH artifact and guest result zero. The disposable negative
changed the search to the full tape instead of the consumed prefix. It
compiled and ran, but the ignored-command assertion correctly failed with
guest result one.

The first setup failed in both seed paths with an unsupported nested
negated comparison. Binding the comparison first exposed a separate
move-state merge refusal in the new helper. Keeping the owned resources
outside conditional scopes resolved it. These are observed failure and
resolution sequences, not a claim the compiler now accepts either form.

| Receipt | SHA-256 |
| --- | --- |
| Final artifact, both runners | 954477075ce8db8327e187f9ca65827929f8991ee4f87000619df9f184daaf5e |
| Byte-verified local archive, 25 originals | 951b2b9d01fe4913d530878b40b6af93153b3e3c6f9aa39c416a7e370d5b7703 |
| First product rejection | 85cce85e7faca809517aebd0bbcab7b0aae8df37cb27d9c33c46761ddb4cd586 |
| First independent rejection | e7a28c5a4f196129fa26cba9ae5b20526cf74adfeef869f8e7a9f2f02a1f5dd6 |
| Second product rejection | 33f8f77ed8ec711e3463f08688dc14afa8289a6071376362be9e055c5598f82d |
| Negative guest output | b550fb7aab7453ef76e18a2c2a8153782900d98ed93c23b7b9ca0ce49736f8cc |

See the [Gate Drill replay contract](../../showcases/gate_drill/README.md).
