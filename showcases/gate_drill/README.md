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
