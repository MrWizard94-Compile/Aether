#!/usr/bin/env python3
"""Verify and run only the straight-line Whole main profile, without Rust."""
import argparse
from operator import add, mul, sub
from pathlib import Path

from aeth11 import MAX_ARTIFACT, ProfileError, Reader, load

BINARY = {10: add, 11: sub, 12: mul}
MAX_STEPS = 1024
MAX_STACK = 256
MIN_WHOLE = -(1 << 63)
MAX_WHOLE = (1 << 63) - 1


def checked_main(data: bytes):
    weaves, names = load(data)
    index = names.get("main")
    if index is None:
        raise ProfileError("missing main")
    main = weaves[index]
    if main.parameters or main.result != 2 or main.slots:
        raise ProfileError("Whole main must have no arguments or locals")
    r = Reader(main.code)
    depth = 0
    plan = []
    while not r.done():
        if len(plan) >= MAX_STEPS:
            r.fail("Whole main exceeds step limit")
        opcode = r.u(1)
        if opcode == 2:
            plan.append((opcode, int.from_bytes(r.take(8), "little", signed=True)))
            depth += 1
            if depth > MAX_STACK:
                r.fail("Whole main exceeds stack limit")
        elif opcode in BINARY:
            if depth < 2:
                r.fail("Whole main arithmetic stack underflow")
            plan.append((opcode, None))
            depth -= 1
        elif opcode == 9:
            if depth != 1 or not r.done():
                r.fail("Whole main must end with one value and no trailing instructions")
            return plan
        else:
            r.fail("opcode outside the straight-line Whole main profile")
    r.fail("Whole main requires a terminating yield")


def run(data: bytes) -> int:
    plan = checked_main(data)
    stack = []
    for opcode, value in plan:
        if opcode == 2:
            stack.append(value)
        else:
            right = stack.pop()
            result = BINARY[opcode](stack.pop(), right)
            if not MIN_WHOLE <= result <= MAX_WHOLE:
                raise ProfileError("Whole arithmetic overflow")
            stack.append(result)
    return stack[0]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("artifact", type=Path)
    args = parser.parse_args()
    try:
        with args.artifact.open("rb") as source:
            result = run(source.read(MAX_ARTIFACT + 1))
    except (OSError, ProfileError) as error:
        parser.exit(1, f"AETH stage-0 run refused input: {error}\n")
    print(f"AETH stage-0 Whole main returned {result}")


if __name__ == "__main__":
    main()
