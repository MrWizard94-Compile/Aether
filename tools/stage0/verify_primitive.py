#!/usr/bin/env python3
"""Verify typed dataflow for AETH v11 total, primitive guest weaves; never run them."""
import argparse
from collections import deque
from pathlib import Path

from aeth11 import (ACCESS_ARENA, ALLOCATE_BUFFER, APPEND_BUFFER, ARENA,
                    ATLAS_HOST_CALL, AT_BUFFER, BUFFER_TYPES, COUNT_BUFFER, DECLARE_ARENA,
                    MAKE_BUFFER, MAKE_RECORD, MAX_ARTIFACT, OPS, READ_FIELD, ProfileError,
                    load, opname)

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
    if weave.arena_bytes:
        if (weave.ops["arena"] != 1 or weave.instructions[0][1] != DECLARE_ARENA
                or sum(t == ARENA for t, _ in weave.locals) != 1):
            raise ProfileError("resource main requires one leading Arena and one Arena local")
        following = weave.instructions[0][0]
        store = weave.instructions.get(following)
        if (not store or store[1] != 4 or weave.locals[store[2][0]] != (ARENA, False)
                or any(op in (22, 23) and args[0] in (0, following)
                       for _, op, args in weave.instructions.values())):
            raise ProfileError("resource main must initialize its Arena once")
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
                resource = weave.arena_bytes and (t == ARENA or t in BUFFER_TYPES.values())
                stack = transfer((("fresh", t, None) if resource else t,), ())
                allocated |= bit
                live |= bit
            else:
                if not live & bit:
                    fail("uninitialized or moved local")
                if t == ARENA:
                    fail("Arena local permits only scoped access")
                if weave.arena_bytes and t in BUFFER_TYPES.values():
                    if op == 7:
                        fail("buffer owner cannot be revised")
                    if op == 6 and ("borrow", t, slot) in stack:
                        fail("cannot move a buffer with a live borrow")
                    stack = transfer((), (("move" if op == 6 else "borrow", t, slot),))
                    if op == 6:
                        live &= ~bit
                elif op == 7:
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
        elif op == DECLARE_ARENA:
            stack = transfer((), (("fresh", ARENA, None),))
        elif op == MAKE_BUFFER:
            stack = transfer((), (("fresh", BUFFER_TYPES[args[0]], None),))
        elif op == ACCESS_ARENA:
            slot = args[0]
            if (weave.locals[slot][0] != ARENA or not live & (1 << slot)
                    or any(isinstance(v, tuple) and v[0] == "access" for v in stack)):
                fail("arena access requires an exclusive live Arena")
            stack = transfer((), (("access", ARENA, slot),))
        elif op in (ALLOCATE_BUFFER, APPEND_BUFFER, AT_BUFFER):
            element, slot = args
            buffer_type = BUFFER_TYPES[element]
            if op == AT_BUFFER:
                if weave.locals[slot] != (element, True) or not live & (1 << slot):
                    fail("buffer lookup requires a live mutable fallback of the element type")
                if (len(stack) < 2 or not isinstance(stack[-2], tuple)
                        or stack[-2][:2] != ("borrow", buffer_type)):
                    fail("buffer lookup requires a matching borrow")
                stack = transfer((stack[-2], WHOLE), (TRUTH,))
            else:
                bit = 1 << slot
                if weave.locals[slot] != (buffer_type, True) or not allocated & bit or live & bit:
                    fail("operation requires the moved destination buffer owner")
                moved = ("move", buffer_type, slot)
                if op == ALLOCATE_BUFFER:
                    if (len(stack) < 3 or not isinstance(stack[-3], tuple)
                            or stack[-3][:2] != ("access", ARENA)):
                        fail("buffer allocation requires scoped Arena access")
                    stack = transfer((stack[-3], moved, WHOLE), (TRUTH,))
                else:
                    stack = transfer((moved, element), (TRUTH,))
                live |= bit
        elif op == COUNT_BUFFER:
            if not stack or not isinstance(stack[-1], tuple) or stack[-1][0] != "borrow":
                fail("buffer count requires a borrow")
            stack = transfer((stack[-1],), (WHOLE,))
        elif op in (21, ATLAS_HOST_CALL):
            if weave.arena_bytes and any(isinstance(v, tuple) for v in stack):
                fail("resource operands cannot cross calls")
            callee = functions[args[0]]
            stack = transfer(tuple(t for t, _ in callee.parameters), (callee.result,))
        elif op == 22:
            stack = transfer((TRUTH,), ())
            successors = (next_offset, args[0])
        elif op == 23:
            successors = (args[0],)
        else:
            fail("unsupported instruction")

        if (weave.arena_bytes and op in (22, 23)
                and any(isinstance(v, tuple) for v in stack)):
            fail("resource operands cannot cross branches")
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


def verified_program(data: bytes, *, atlas_ports=False, text_input_port=False,
                     record_values=False, arena_buffers=False):
    weaves, names = load(data, atlas_ports=atlas_ports, text_input_port=text_input_port,
                         record_values=record_values, arena_buffers=arena_buffers)
    if "main" not in names:
        raise ProfileError("missing main")
    main = weaves[names["main"]]
    if main.host or main.parameters or main.result != WHOLE:
        raise ProfileError("invalid main signature")
    if arena_buffers and any(op == 21 and args[0] == names["main"]
                             for w in weaves for _, op, args in w.instructions.values()):
        raise ProfileError("resource main cannot be called as a weave")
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
