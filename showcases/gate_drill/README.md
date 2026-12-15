# Gate Drill: headless Aether rules

This is a local, headless acceptance slice for the shared stdlib event tape,
not a replacement for CMSP or its console. The board and expected move traces
come from [the pinned CMSP reference](https://github.com/MrWizard94-Compile/Composable-Modularized-Software-Platform/blob/0deefa50d6580719f0e30a61112915335aeca8cb/src/modules/drill.test.ts).
Aether owns the move, wall, pit, gate and terminal-state rules. Both the
headless and terminal builds explicitly import the same authored board from
[content v1](content_v1.ae); neither the rules nor the host embeds a copy.
The module path identifies the wired-in content version, not a dynamic level
selector or a content hash in the save file. It retains the original board,
wire format and save behavior. Do not replace this v1 board in place for a
release: changed content needs a new module and an explicit save identity.

For authored content checks, [board layout admission](board_layout.ae)
accepts revision 1 layouts with a closed wall border, an open spawn at
(1,1), exactly one gate, and only supported tiles. It returns the exact
layout and gate index or an explicit absent result. This is a structural
check, not a solvability test. Neither the existing rules nor the save
format uses the new admission contract yet.

    aether project build gate-drill-board-layout.project.json --output board-layout.aeth
    aether run board-layout.aeth

The opt-in [board route check](board_route.ae) composes structural admission
with a shortest safe route calculation. It reports invalid layout (0), no
safe route (1), or reachable (2), with the shortest number of one-cell moves
when reachable and `-1` otherwise. Pits and walls cannot be crossed. It does
not select a runtime board or change saves, rules, or the console.

    aether project build gate-drill-board-route.project.json --output board-route.aeth
    aether run board-route.aeth

Build from the Aether repository root:

    aether project build gate-drill.project.json --output gate-drill.aeth
    aether run gate-drill.aeth

The program constructs command tapes in Aether and tests a win at tick four,
loss at tick two, north-wall bump at tick one, no further move after a win,
and replaying the suffix from an in-memory checkpoint. It also refuses
malformed frames, unknown commands, unsupported operands and invalid
checkpoint shape, cursor or fields. Replay validates its half-open event range through the shared stdlib tape,
including empty ranges at the end. The fixture returns Whole zero only
after comparing exact expected state bytes. The product CLI prints this
guest result independently of its shell exit status.

The rules also expose a zero-based lookup for the last replayed move in a
given direction. It replays from the actual start state, then searches only
the consumed prefix. A wall bump counts as a command; a command after
winning or losing does not. Malformed or refused tapes, invalid direction
codes, and absent matches return the caller's fallback. This is a query for
replay tools and does not change input, save formats, board content, or terminal
commands.
The portable input is the common three-byte event frame, with direction
1=north, 2=east, 3=south, 4=west and a zero operand for this application.
The checkpoint is five bytes: x, y, tick, outcome, and bump. The rules verify
structure and field consistency, not that an arbitrary supplied checkpoint
is historically reachable. It is not a compatible CMSP save document and is
not written or made durable. The scenario has no UI, audio, live input,
separate application runner, clock or file permissions. A tracked
independent interpreter test compares AETH bytes and the exact observable
guest result against the product route.

The standalone C99 runtime also forges and runs this headless project from a
prepared module catalog. Its artifact matches the Python stage-0 artifact
byte-for-byte. The gate checks a Whole zero on standard output and the replay
witness on standard error, with an empty executable search path for both C99
processes. Python prepares the catalog and provides the reference comparison;
this is not a standalone project-manifest CLI. The same C99 profile refuses
the interactive console's host weave and does not publish an artifact.


## Opt-in route view for caller-owned hosts

`gate-drill-view.project.json` exposes the pure `route_view(Text) -> Text`
export. It uses the same board, replay and typed view modules as the terminal,
without a guest file, device, or display grant. It does not replace the terminal
project or change the artifact identity used by version-2 saves.

Call with zero to 128 lowercase direction letters (`nesw`); prefix with `@`
to also request the 25-tile `FRAME1` line. The result is either
`DVIEW1 OK\n` followed by the terminal's usual state and optional frame lines,
or exactly `DVIEW1 REFUSED\n`. A terminal state may consume fewer moves than
requested, just as in raw console replay; a host committing a whole route must
check that the returned tick equals the tape length. Invalid UTF-8 is a host
input error, not a guest refusal. Hosts should bound requests to 129 bytes,
accept only the specified response shape, and treat transport errors separately.

The standalone C99 `forge` and `call` commands accept this module catalog and
export; `call` reads an explicitly named caller-side input file. Python still
prepares the catalog for the native regression test. This is a pure view API,
not a new interactive console or an alternate save-file reader.

## Play in a terminal

From the repository root, with Python 3.10 or newer:

    python -B showcases/gate_drill/play.py

Enter one direction per line: n, e, s, w. The runner is @, the pit is P,
the gate is G, and # is a wall. The terminal renders an Aether-produced FRAME1 view: five decimal state
fields and 25 ASCII tiles, row-major, with one player marker. The same
guest board supplies movement and outcomes, so the host has no duplicate
layout. The display request is an @ prefix on the bounded caller-granted
command text; the raw tape route still returns the original state line.
The entry unit projects the replay bytes into a typed Aether view result.
The console imports `drill_view` and `decode_view` from `showcases/gate_drill/view.ae` across module boundaries while the host opts in to the existing immutable-record verifier; the tape, `rules.ae`, and `stdlib/event_stream.ae` remain strictly primitive, and checkpoint formats stay unchanged.
The guest never grants itself a display, file, or device capability, and
the existing independent interpreter and command tape remain unchanged. Rebuild an
older console artifact before passing it to the FRAME1-aware host. Use `undo`,
`redo`, `save`, `restore`, `reset`, and `q`.

`undo` removes one consumed direction from the current tape and reruns the
remaining prefix through Aether before changing the display. It can remove
a wall bump or back out of a win or loss. A direction ignored after a
terminal outcome was never appended and does not require a separate undo.
Undoing an empty tape is a no-op. Undo does not rewrite a memory checkpoint
or a save file; use `save` explicitly to replace one.

`redo` reapplies the most recently undone command by replaying through
Aether again. Commands are reapplied in their original order. A new accepted
direction, a successful restore, or reset clears redo history. An ignored
or refused command does not clear it. Redo history is session-only and is
not written into v1 or v2 saves. Use `undo N` or `redo N` for several
consumed directions at once, with an ASCII decimal count from 1 to 128.
If fewer directions are available, or the replay refuses the result,
nothing changes. A successful batch draws only the final board, in the
same state as executing the constituent commands one at a time.

To apply a route at once, type `route eess` (up to 56 direction letters).
The runner replays the proposed tape once and draws only the result.
A wall bump counts as a consumed command; a route that overruns the tape
or ends with any direction after a win or loss changes nothing, including
redo and the saved checkpoint. A successful route behaves like new input,
so it clears redo. Each direction remains independently undoable.

Use `preview eess` to see the resulting board and outcome before committing
the route. The same bounds and complete-replay check apply. A preview keeps
current play, undo/redo history, and the saved checkpoint unchanged; the next
command still starts from the live board, not the preview.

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
The checksum is not authentication, and this is not a CMSP-compatible save.
The guest never sees the host path. No Rust executable is needed to compile
or play through this route.

To prevent replay against different rules or level content, use a **new**
save path and opt into an artifact-bound v2 save:

    python -B showcases/gate_drill/play.py --save-file "gate-drill-v2.save" --bind-save-to-artifact

Restart with the same flags and exact compiled AETH bytes. The guest still
validates the tape before it becomes live. The v2 header binds it to a SHA-256
digest of the entire artifact, ahead of the direction bytes and the ordinary
corruption checksum. Even a compatible rebuild with different bytes will
refuse the save; keep the original artifact for replay. V1 remains the default
and is not interpreted as V2, and neither format authenticates a save.

## Opt-in tape edit preview

The [tape edit preview project](../../gate-drill-edit-preview.project.json)
exercises the pure `edit_preview.ae` API, separate from the interactive
console. Provide the current and expected complete framed tapes, a half-open
frame range, and a replacement tape. The API compares the tape bytes,
including frames after a terminal state, and does not replay a stale source.
Unlike playback, the edit preview checks every source and proposed command,
even if replay would stop before consuming it.

The returned record carries a status and the prior and proposed five-byte
states. Status `0` accepts, `1` refuses an invalid source, `2` refuses an
invalid splice, `3` refuses invalid proposed commands, and `4` refuses a
stale source. There is no proposed state on refusal; the prior state is
available only when the current source matched and replayed successfully.

This API does not write, commit, or save an edit. A caller that changes
state later must compare the live tape again. The shipped console and
both save formats are unchanged.

## Opt-in last consumed direction

The [direction lookup project](../../gate-drill-direction-match.project.json)
exercises the pure `last_consumed_direction(Bytes, Whole) -> event_match`
API in `direction_match.ae`. It replays from the standard start, then searches
only the consumed prefix of the tape for the requested direction (1–4).
A wall bump counts as a consumed move. A well-framed tail after a win or loss
never contributes a match, even if it repeats an earlier direction.

`valid=false` refuses invalid framing, a refused replay, or an unsupported
direction. `valid=true, found=false` represents a valid replay with no match.
A found record carries a zero-based absolute frame index and operand `0`, as
required by the direction command format. An unfound result carries index
`-1` and operand `0`; check the flags rather than using either sentinel alone.

The original fallback lookup, shipped console, and save formats are unchanged.
