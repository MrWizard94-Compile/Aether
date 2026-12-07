#!/usr/bin/env python3
"""Terminal presentation for the Aether-owned Gate Drill game."""
import argparse
import json
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools" / "stage0"))

from aeth11 import ProfileError
from forge_primitive import bounded_read, forge
from run_text_input import run

RESULT = re.compile(rb"([1-3]) ([1-3]) ([0-9]{1,3}) ([0-2]) ([01])\n")


def build():
    manifest = ROOT / "gate-drill-console.project.json"
    units = [(u["path"], u["role"], (ROOT / u["path"]).read_text(encoding="utf-8"))
             for u in json.loads(manifest.read_bytes())["units"]]
    main, = (name for name, role, _ in units if role == "main")
    catalog = f"aether.seed-modules/v1\nentry {main}\npackages 0\nunits {len(units)}\n"
    catalog += "".join(f"unit {name} {role} {len(source)}\n" for name, role, source in units)
    catalog += "source\n" + "".join(source for _, _, source in units)
    return forge(bounded_read(ROOT / "seed" / "aether_seed.aeth"), catalog.encode("utf-8"),
                 modules=True, text_input_output=True)


def state(artifact, tape):
    result, output = run(artifact, object_name="commands", data=tape)
    fields = RESULT.fullmatch(output)
    if result != 0 or fields is None:
        raise ProfileError("Aether refused the command tape or returned invalid display data")
    x, y, tick, phase, bump = map(int, fields.groups())
    if tick > min(len(tape), 128):
        raise ProfileError("Aether returned a display tick outside the tape")
    return x, y, tick, phase, bump


def draw(view, output):
    x, y, tick, phase, bump = view
    board = [list(row) for row in ("#####", "#...#", "#.P.#", "#..G#", "#####")]
    board[y][x] = "@"
    for row in board:
        print("".join(row), file=output)
    label = ("Playing", "Win", "Loss")[phase]
    print(f"{label} | tick {tick} | ({x},{y})" + (" | wall bump" if bump else ""), file=output)


def play(artifact, commands, output):
    tape = b""
    checkpoint = None
    view = state(artifact, tape)
    print("Gate Drill | @ runner | P pit | G gate | # wall", file=output)
    print("Commands: n e s w | save | restore | reset | q", file=output)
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
        if command == "q":
            return
        if command == "save":
            checkpoint = tape
            print("Saved in memory.", file=output)
            continue
        if command == "restore":
            if checkpoint is None:
                print("No checkpoint.", file=output)
                continue
            tape = checkpoint
            view = state(artifact, tape)
            print("Restored.", file=output)
        elif command == "reset":
            tape = b""
            view = state(artifact, tape)
        elif command in ("n", "e", "s", "w"):
            if len(tape) == 128:
                print("Move limit reached for this tape. Reset or restore.", file=output)
                continue
            proposed = tape + command.encode("ascii")
            next_view = state(artifact, proposed)
            if next_view[2] == view[2]:
                print("No move applied.", file=output)
            else:
                tape, view = proposed, next_view
        else:
            print("Unknown command.", file=output)
            continue
        draw(view, output)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--artifact", type=Path, help="Previously built Gate Drill console AETH")
    args = parser.parse_args()
    try:
        play(bounded_read(args.artifact) if args.artifact else build(), sys.stdin, sys.stdout)
    except (OSError, ProfileError) as error:
        parser.exit(1, f"Gate Drill refused: {error}\n")


if __name__ == "__main__":
    main()
