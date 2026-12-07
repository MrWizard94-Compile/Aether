#!/usr/bin/env python3
"""Verify typed dataflow for AETH v11 total, primitive guest weaves; never run them."""
import argparse
from collections import deque
from pathlib import Path

from aeth11 import ATLAS_HOST_CALL, MAKE_RECORD, MAX_ARTIFACT, OPS, READ_FIELD, ProfileError, load, opname

TEXT, WHOLE, TRUTH, BYTES = range(1, 5)
MAX_STACK = 256
MAX_SLOTS = 1024
MAX_RETAINED_STACK_CELLS = 1_000_000
# Ordered stack inputs, then optional outputs. Special cases have transfer
# functions for locals, generic types, and control flow.
SIGNATURES = {
    1: ((), (TEXT,)), 2: ((), (WHOLE,)), 3: ((), (TRUTH,)), 24: ((), (BYTES,)),
    8: ((TEXT,), ()),
    **{op: ((WHOLE, WHOLE), (WHOLE,)) for op in (10, 11, 12, 25, 26)},
    13: ((WHOLE, WHOLE), (TRUTH,)), 15: ((TRUTH,), (TRUTH,)),
    16: ((TEXT, TEXT), (TEXT,)), 17: ((TEXT,), (WHOLE,)), 18: ((TEXT, WHOLE), (WHOLE,)),
    19: ((TEXT, WHOLE, WHOLE), (TEXT,)),
    27: ((BYTES, BYTES), (BYTES,)), 28: ((BYTES, WHOLE), (BYTES,)),
    29: ((BYTES,), (WHOLE,)), 30: ((BYTES, WHOLE), (WHOLE,)),
    31: ((BYTES, WHOLE, WHOLE), (BYTES,)),
    32: ((TEXT,), (BYTES,)), 33: ((BYTES,), (TEXT,)),
    34: ((TEXT, TEXT, WHOLE), (WHOLE,)), 35: ((TEXT,), (WHOLE,)),
    **{op: ((WHOLE,), (BYTES,)) for op in (36, 37, 42)},
    **{op: ((BYTES, WHOLE), (WHOLE,)) for op in (38, 39)},
    **{op: ((BYTES, WHOLE, WHOLE), (BYTES,)) for op in (40, 41)},
}
assert set(SIGNATURES) | {4, 5, 6, 7, 9, 14, 20, 21, 22, 23} == set(range(1, len(OPS)))


def verify_weave(weave, functions):
    if weave.slots > MAX_SLOTS:
        raise ProfileError(f"{weave.name}: local count exceeds verifier limit")
    # A distinct exact state at each byte offset. Locals are two bitsets:
    # allocated once by STORE, and readable until MOVE empties the slot.
    initial = (1 << len(weave.parameters)) - 1
    reached = {0: ((), initial, initial)}
    pending = deque([0])
    retained = 0
    yielded = False

    while pending:
        offset = pending.popleft()
        stack, allocated, live = reached[offset]
        next_offset, op, args = weave.instructions[offset]

        def fail(reason):
            raise ProfileError(f"{weave.name}+{offset} {opname(op)}: {reason}")

        def transfer(inputs, outputs):
            if inputs and (len(stack) < len(inputs) or stack[-len(inputs):] != inputs):
                fail("operand stack has the wrong type or depth")
            result = (stack[:-len(inputs)] if inputs else stack) + outputs
            if len(result) > MAX_STACK:
                fail("operand stack exceeds verifier limit")
            return result

        successors = (next_offset,)
        if op in SIGNATURES:
            stack = transfer(*SIGNATURES[op])
        elif op in (4, 5, 6, 7):
            (slot,) = args
            t, mutable = weave.locals[slot]
            bit = 1 << slot
            if op == 4:
                if allocated & bit:
                    fail("already initialized local")
                stack = transfer((t,), ())
                allocated |= bit
                live |= bit
            else:
                if not live & bit:
                    fail("uninitialized or moved local")
                if op == 7:
                    if not mutable:
                        fail("immutable revision")
                    stack = transfer((t,), ())
                else:
                    stack = transfer((), (t,))
                    if op == 6:
                        live &= ~bit
        elif op == 9:
            if stack != (weave.result,):
                fail("yield must return exactly the declared result")
            yielded = True
            successors = ()
        elif op == 14:
            if len(stack) < 2 or stack[-1] != stack[-2] or stack[-1] not in (TEXT, WHOLE, TRUTH, BYTES):
                fail("same requires matching operands")
            stack = stack[:-2] + (TRUTH,)
        elif op == 20:
            if not stack or stack[-1] not in (TEXT, WHOLE, TRUTH):
                fail("render requires Text, Whole, or Truth")
            stack = stack[:-1] + (TEXT,)
        elif op == MAKE_RECORD:
            stack = transfer(args[1:], (args[0],))
        elif op == READ_FIELD:
            stack = transfer((args[0],), (args[2],))
        elif op in (21, ATLAS_HOST_CALL):
            callee = functions[args[0]]
            stack = transfer(tuple(t for t, _ in callee.parameters), (callee.result,))
        elif op == 22:
            stack = transfer((TRUTH,), ())
            successors = (next_offset, args[0])
        elif op == 23:
            successors = (args[0],)
        else:
            fail("unsupported instruction")

        state = (stack, allocated, live)
        for target in successors:
            if target not in weave.instructions:
                fail("control flow falls off weave before yield")
            if target not in reached:
                retained += len(stack)
                if retained > MAX_RETAINED_STACK_CELLS:
                    fail("retained operand state exceeds verifier limit")
                reached[target] = state
                pending.append(target)
            elif reached[target] != state:
                fail(f"conflicting stack or local state at join {target}")

    if not yielded:
        raise ProfileError(f"{weave.name}: no reachable yield")
    if len(reached) != len(weave.instructions):
        raise ProfileError(f"{weave.name}: unreachable instructions")
    return len(reached)


def verified_program(data: bytes, *, atlas_ports=False, text_input_port=False, record_values=False):
    weaves, names = load(data, atlas_ports=atlas_ports, text_input_port=text_input_port,
                         record_values=record_values)
    if "main" not in names:
        raise ProfileError("missing main")
    main = weaves[names["main"]]
    if main.host or main.parameters or main.result != WHOLE:
        raise ProfileError("invalid main signature")
    for name in ("compile", "compile_bundle", "compile_modules"):
        if name in names:
            entry = weaves[names[name]]
            if entry.parameters != ((TEXT, 2),) or entry.result != BYTES:
                raise ProfileError(f"invalid {name} signature")
    return weaves, names, sum(verify_weave(w, weaves) for w in weaves if not w.host)


def verify(data: bytes):
    weaves, _, instructions = verified_program(data)
    return len(weaves), instructions


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("artifact", type=Path)
    args = parser.parse_args()
    try:
        with args.artifact.open("rb") as source:
            count, instructions = verify(source.read(MAX_ARTIFACT + 1))
    except (OSError, ProfileError) as error:
        parser.exit(1, f"AETH stage-0 verification refused input: {error}\n")
    print(f"AETH stage-0 verified {count} primitive weaves and {instructions} typed instructions")


if __name__ == "__main__":
    main()
