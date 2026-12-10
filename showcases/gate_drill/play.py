#!/usr/bin/env python3
"""Terminal presentation for the Aether-owned Gate Drill game."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools" / "stage0"))

from aeth11 import ProfileError
from forge_primitive import bounded_read, forge
from run_text_input import run
from tape_file import TapeFileError, read_tape, write_tape

SAVE_TAG = b"AETHER GATE-DRILL TAPE v1\n"
BOUND_SAVE_PREFIX = b"AETHER GATE-DRILL TAPE v2\n"
MOVE_LIMIT = 128

RESULT = re.compile(rb"([1-3]) ([1-3]) ([0-9]{1,3}) ([0-2]) ([01])\nFRAME1 ([#.@PG]{25})\n")


def build():
    manifest = ROOT / "gate-drill-console.project.json"
    units = [(u["path"], u["role"], (ROOT / u["path"]).read_text(encoding="utf-8"))
             for u in json.loads(manifest.read_bytes())["units"]]
    main, = (name for name, role, _ in units if role == "main")
    catalog = f"aether.seed-modules/v1\nentry {main}\npackages 0\nunits {len(units)}\n"
    catalog += "".join(f"unit {name} {role} {len(source)}\n" for name, role, source in units)
    catalog += "source\n" + "".join(source for _, _, source in units)
    return forge(bounded_read(ROOT / "seed" / "aether_seed.aeth"), catalog.encode("utf-8"),
                 modules=True, text_input_output=True, record_values_output=True)


def read_view(artifact, tape):
    result, output = run(artifact, object_name="commands", data=b"@" + tape, record_values=True)
    fields = RESULT.fullmatch(output)
    if result != 0 or fields is None:
        raise ProfileError("Aether refused the command tape or returned invalid display data")
    x, y, tick, phase, bump = map(int, fields.groups()[:5])
    frame = fields.group(6)
    if tick > min(len(tape), MOVE_LIMIT):
        raise ProfileError("Aether returned a display tick outside the tape")
    if frame.count(b"@") != 1 or frame[y * 5 + x:y * 5 + x + 1] != b"@":
        raise ProfileError("Aether returned inconsistent player coordinates")
    return (x, y, tick, phase, bump), frame


def state(artifact, tape):
    return read_view(artifact, tape)[0]


def draw(view, output):
    (x, y, tick, phase, bump), frame = view
    for offset in range(0, 25, 5):
        print(frame[offset:offset + 5].decode("ascii"), file=output)
    label = ("Playing", "Win", "Loss")[phase]
    print(f"{label} | tick {tick} | ({x},{y})" + (" | wall bump" if bump else ""), file=output)


def save_tag(artifact, *, bind_artifact):
    return BOUND_SAVE_PREFIX + sha256(artifact).digest() if bind_artifact else SAVE_TAG


def play(artifact, commands, output, *, save_file=None, bind_artifact=False):
    tag = save_tag(artifact, bind_artifact=bind_artifact)
    tape = b""
    undone = b""
    checkpoint = None
    view = read_view(artifact, tape)
    print("Gate Drill | @ runner | P pit | G gate | # wall", file=output)
    print("Commands: n e s w | route DIRECTIONS | preview DIRECTIONS | undo [N] | redo [N] | save | restore | reset | q",
          file=output)
    draw(view, output)
    while True:
        print("> ", end="", file=output, flush=True)
        line = commands.readline(65)
        if not line:
            return
        if len(line) == 65 and not line.endswith("\n"):
            print("Command too long; session ended.", file=output)
            return
        command = line.strip().lower()
        words = command.split()
        count = 1
        if len(words) > 1 and words[0] in ("undo", "redo"):
            if len(words) != 2 or re.fullmatch(r"[1-9][0-9]{0,2}", words[1]) is None:
                print(f"Usage: {words[0]} [1-{MOVE_LIMIT}].", file=output)
                continue
            command, count = words[0], int(words[1])
            if count > MOVE_LIMIT:
                print(f"Usage: {command} [1-{MOVE_LIMIT}].", file=output)
                continue
        if command == "q":
            return
        if command == "save":
            if save_file is None:
                checkpoint = tape
                print("Saved in memory.", file=output)
            else:
                try:
                    write_tape(save_file, tape, tag=tag, limit=MOVE_LIMIT)
                except (OSError, TapeFileError) as error:
                    print(f"Save refused: {error}", file=output)
                    continue
                print("Saved to file.", file=output)
            continue
        if command == "restore":
            if save_file is None and checkpoint is None:
                print("No checkpoint.", file=output)
                continue
            try:
                restored = (checkpoint if save_file is None else
                            read_tape(save_file, tag=tag, limit=MOVE_LIMIT))
                restored_view = read_view(artifact, restored)
                if restored_view[0][2] != len(restored):
                    raise TapeFileError("tape contains moves after a terminal outcome")
            except (OSError, TapeFileError, ProfileError) as error:
                print(f"Restore refused: {error}", file=output)
                continue
            tape, view, undone = restored, restored_view, b""
            print("Restored.", file=output)
        elif command == "undo":
            if not tape:
                print("Nothing to undo.", file=output)
                continue
            if count > len(tape):
                print(f"Undo refused: only {len(tape)} available.", file=output)
                continue
            proposed = tape[:-count]
            try:
                previous_view = read_view(artifact, proposed)
                if previous_view[0][2] != len(proposed):
                    raise ProfileError("replayed tick does not match the undo prefix")
            except ProfileError as error:
                print(f"Undo refused: {error}", file=output)
                continue
            tape, view, undone = proposed, previous_view, tape[-count:] + undone
            print("Undid one command." if count == 1 else f"Undid {count} commands.", file=output)
        elif command == "redo":
            if not undone:
                print("Nothing to redo.", file=output)
                continue
            if count > len(undone):
                print(f"Redo refused: only {len(undone)} available.", file=output)
                continue
            proposed = tape + undone[:count]
            try:
                next_view = read_view(artifact, proposed)
                if next_view[0][2] != len(proposed):
                    raise ProfileError("replayed tick does not match the redo prefix")
            except ProfileError as error:
                print(f"Redo refused: {error}", file=output)
                continue
            tape, view, undone = proposed, next_view, undone[count:]
            print("Redid one command." if count == 1 else f"Redid {count} commands.", file=output)
        elif command == "reset":
            tape = b""
            undone = b""
            view = read_view(artifact, tape)
        elif words and words[0] in ("route", "preview"):
            action = words[0]
            if len(words) != 2 or re.fullmatch(r"[nesw]{1,56}", words[1]) is None:
                print(f"Usage: {action} DIRECTIONS (1-56 letters: n e s w).", file=output)
                continue
            directions = words[1].encode("ascii")
            proposed = tape + directions
            if len(proposed) > MOVE_LIMIT:
                print(f"{action.title()} refused: only {MOVE_LIMIT - len(tape)} tape slots available.", file=output)
                continue
            try:
                next_view = read_view(artifact, proposed)
                if next_view[0][2] != len(proposed):
                    raise ProfileError("replay did not consume every route command")
            except ProfileError as error:
                print(f"{action.title()} refused: {error}", file=output)
                continue
            if action == "preview":
                print("Preview only; no commands applied.", file=output)
                draw(next_view, output)
                continue
            tape, view, undone = proposed, next_view, b""
            unit = "command" if len(directions) == 1 else "commands"
            print(f"Applied route ({len(directions)} {unit}).", file=output)
        elif command in ("n", "e", "s", "w"):
            if len(tape) == MOVE_LIMIT:
                print("Move limit reached for this tape. Undo, reset or restore.", file=output)
                continue
            proposed = tape + command.encode("ascii")
            next_view = read_view(artifact, proposed)
            if next_view[0][2] == view[0][2]:
                print("No move applied.", file=output)
            else:
                tape, view, undone = proposed, next_view, b""
        else:
            print("Unknown command.", file=output)
            continue
        draw(view, output)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--artifact", type=Path, help="Previously built Gate Drill console AETH")
    parser.add_argument("--save-file", type=Path,
                        help="Use this explicit host file for save and restore (save replaces it).")
    parser.add_argument("--bind-save-to-artifact", action="store_true",
                        help="Use v2 saves that restore only with the exact same AETH artifact.")
    args = parser.parse_args()
    if args.bind_save_to_artifact and args.save_file is None:
        parser.error("--bind-save-to-artifact requires --save-file")
    try:
        play(bounded_read(args.artifact) if args.artifact else build(), sys.stdin, sys.stdout,
             save_file=args.save_file, bind_artifact=args.bind_save_to_artifact)
    except (OSError, ProfileError) as error:
        parser.exit(1, f"Gate Drill refused: {error}\n")


if __name__ == "__main__":
    main()
