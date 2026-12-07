# Gate Drill: headless Aether rules

This is a local, headless acceptance slice for the shared stdlib event tape,
not a replacement for CGP or its console. The board and expected move traces
come from [the pinned CGP reference](https://github.com/MrWizard94-Compile/Composable-Game-Platform/blob/0deefa50d6580719f0e30a61112915335aeca8cb/src/modules/drill.test.ts).
Aether owns the move, wall, pit, gate and terminal-state rules.

Build from the Aether repository root:

    aether project build gate-drill.project.json --output gate-drill.aeth
    aether run gate-drill.aeth

The program constructs command tapes in Aether and tests a win at tick four,
loss at tick two, north-wall bump at tick one, no further move after a win,
and replaying the suffix from an in-memory checkpoint. It also refuses
malformed frames, unknown commands, unsupported operands and invalid
checkpoint shape, cursor or fields. The fixture returns Whole zero only
after comparing exact expected state bytes. The product CLI prints this
guest result independently of its shell exit status.

The portable input is the common three-byte event frame, with direction
1=north, 2=east, 3=south, 4=west and a zero operand for this application.
The checkpoint is five bytes: x, y, tick, outcome, and bump. The rules verify
structure and field consistency, not that an arbitrary supplied checkpoint
is historically reachable. It is not a compatible CGP save document and is
not written or made durable. The scenario has no UI, audio, live input,
separate application runner, clock or file permissions. A tracked
independent interpreter test compares AETH bytes and the exact observable
guest result against the product route.


## Play in a terminal

From the repository root, with Python 3.10 or newer:

    python -B showcases/gate_drill/play.py

Enter one direction per line: n, e, s, w. The runner is @, the pit is P,
the gate is G, and # is a wall. The terminal renders the five-byte state
reported as decimal by Aether. It passes a bounded, caller-granted text
object to the existing independent interpreter; the host never decides
whether a move hits a wall, pit, or gate. Use save, restore, reset, and q.
Without a path, save remembers the tape in this session only. For a
checkpoint you can restore after exiting, start the console with an explicit
path in an existing directory:

    python -B showcases/gate_drill/play.py --save-file "gate-drill.save"

In this mode, `save` replaces that path with a versioned command tape, and
`restore` loads it. Restart with the same path and type `restore` to resume.
The host bounds reads and checks the version and corruption checksum; Aether
replays the tape before the session changes. A rejected restore leaves the
current game alone. The v1 file stores the ASCII header `AETHER GATE-DRILL TAPE v1\n`,
0-128 direction bytes, and a raw SHA-256 digest over the header and tape.
The checksum is not authentication, and this is not a CGP-compatible save.
The guest never sees the host path. No Rust executable is needed to compile
or play through this route.
