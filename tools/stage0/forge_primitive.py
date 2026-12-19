#!/usr/bin/env python3
"""Forge verified primitive AETH v11 from ordinary source, a seed bundle, or a module catalog."""
import argparse
from dataclasses import dataclass
from pathlib import Path
import re

from aeth11 import (ACCESS_ARENA, ALLOCATE_BUFFER, APPEND_BUFFER, ATLAS_HOST_CALL,
                    AT_BUFFER, COUNT_BUFFER, DECLARE_ARENA, MAKE_BUFFER, MAKE_RECORD,
                    MAX_ARTIFACT, READ_FIELD, ProfileError, opname)
from verify_primitive import verified_program

MAX_FUEL = 100_000_000
MAX_WORK = 32 * 1024**3  # conservative aggregate bytes scanned/copied
MAX_LIVE = 32 * 1024**2  # conservative charged stack/local/output payload
MAX_DIAGNOSTICS = 64 * 1024
MAX_FRAMES = 64
MIN_WHOLE = -(1 << 63)
MAX_WHOLE = (1 << 63) - 1
DECIMAL = re.compile(r"0|-?[1-9][0-9]{0,18}", re.ASCII)


BUFFER_METADATA = 16
ARENA_ACCESS = object()
ARENA_OWNER = object()


@dataclass(slots=True)
class BufferValue:
    element: int
    capacity: int = 0
    length: int = 0
    offset: int | None = None

    @property
    def stride(self):
        return 8 if self.element == 2 else 1


@dataclass(frozen=True, slots=True)
class RecordValue:
    schema: int
    fields: tuple
    payload: int


def weight(value):
    if isinstance(value, RecordValue):
        return value.payload
    if isinstance(value, bytes):
        return len(value)
    if isinstance(value, str):
        return len(value) * (1 if value.isascii() else 4)
    return 0


def whole(value):
    if not MIN_WHOLE <= value <= MAX_WHOLE:
        raise ProfileError("Whole arithmetic overflow")
    return value


def division(left, right):
    if right == 0:
        raise ProfileError("division by zero")
    magnitude = abs(left) // abs(right)
    return whole(-magnitude if (left < 0) != (right < 0) else magnitude)


def pack(value, width):
    if not 0 <= value < 1 << (width * 8):
        raise ProfileError("unsigned Whole operand outside encoded width")
    return value.to_bytes(width, "little")


def index_at(raw, index, width=1):
    if not 0 <= index <= len(raw) - width:
        raise ProfileError("byte index outside permitted range")
    return index


def bounded_utf8(text):
    # Avoid allocating a UTF-8 copy for ASCII or small Unicode values solely
    # to count bytes. Any necessary temporary here is at most four MB.
    if len(text) > MAX_ARTIFACT or (weight(text) > MAX_ARTIFACT and
                                    len(text.encode("utf-8")) > MAX_ARTIFACT):
        raise ProfileError("Text exceeds stage-0 value limit")
    return text


def prepare(weave):
    # Restore literals once from the verified wire plan, not on every loop
    # or invocation of the same weave.
    code = {}
    for pc, (following, op, args) in weave.instructions.items():
        if op in (1, 24):
            value = bytes(weave.code[pc + 5:following])
            args = (value.decode("utf-8") if op == 1 else value,)
        elif op == 2:
            args = (int.from_bytes(weave.code[pc + 1:following], "little", signed=True),)
        elif op == 3:
            args = (bool(weave.code[pc + 1]),)
        code[pc] = (following, op, args)
    return code


def execute(weaves, entry, arguments, *, fuel=MAX_FUEL, work=MAX_WORK,
            live_limit=MAX_LIVE, frame_limit=MAX_FRAMES, atlas_ports=None, observer=None):
    # Internal boundary: callers obtain the weaves via verified_program and
    # supply arguments to a fixed, validated host entry ABI.
    if observer is not None:
        observer.result = None
    if not 1 <= frame_limit <= MAX_FRAMES:
        raise ProfileError("invalid live call-frame limit")
    plans = {}

    def frame(index, values):
        weave = weaves[index]
        if index not in plans:
            plans[index] = prepare(weave)
        locals_ = [None] * weave.slots
        locals_[:len(values)] = values
        return weave, plans[index], locals_, []

    weave, code, locals_, stack = frame(entry, arguments)
    callers = []
    spoken = bytearray()
    arena_bytes = weave.arena_bytes
    live = arena_bytes + sum(weight(value) for value in arguments)
    if live > live_limit:
        raise ProfileError("live payload budget exhausted")

    if arena_bytes and arena_bytes > work:
        raise ProfileError("byte-work budget exhausted")
    arena = bytearray(arena_bytes) if arena_bytes else None
    arena_used = 0
    work -= arena_bytes

    if observer is not None:
        observer.start(arguments, fuel, work, live, weave.slots)

    def change(delta):
        nonlocal live
        live += delta
        if live > live_limit:
            raise ProfileError("live payload budget exhausted")

    def charge(size):
        nonlocal work
        work -= size
        if work < 0:
            raise ProfileError("byte-work budget exhausted")

    def push(value):
        change(weight(value))
        stack.append(value)
        if observer is not None:
            observer.retain(value, op, live)

    def pop():
        value = stack.pop()
        if observer is not None:
            observer.release(value)
        change(-weight(value))
        return value

    following = 0
    while fuel > 0:
        fuel -= 1
        pc = following
        following, op, args = code[pc]
        try:
            if op in (1, 2, 3, 24):
                push(args[0])
            elif op in (4, 7):
                slot = args[0]
                value = stack.pop()  # payload moves from stack to local
                if observer is not None:
                    observer.release(locals_[slot])
                change(-weight(locals_[slot]))
                locals_[slot] = value
            elif op == 5:
                push(locals_[args[0]])
            elif op == 6:
                slot = args[0]
                stack.append(locals_[slot])
                locals_[slot] = None
            elif op == 8:
                value = pop()
                charge(weight(value))
                encoded = value.encode("utf-8")
                if len(spoken) + len(encoded) > MAX_DIAGNOSTICS:
                    raise ProfileError("diagnostic output exceeds stage-0 limit")
                change(len(encoded))
                spoken.extend(encoded)
            elif op == 9:
                value = stack[-1]
                if not callers:
                    if observer is not None:
                        observer.finish(fuel, work, live, locals_, value)
                    return value, bytes(spoken)
                # Drop only the callee locals. Its single yielded stack item
                # moves to the suspended caller without a second charge.
                if observer is not None:
                    observer.leave(locals_)
                change(-sum(weight(item) for item in locals_))
                weave, code, locals_, stack, following = callers.pop()
                stack.append(value)
            elif op in (10, 11, 12, 13, 14, 25, 26):
                right, left = pop(), pop()
                if op == 10:
                    value = whole(left + right)
                elif op == 11:
                    value = whole(left - right)
                elif op == 12:
                    value = whole(left * right)
                elif op == 13:
                    value = left < right
                elif op == 14:
                    charge(min(weight(left), weight(right)))
                    value = left == right
                else:
                    quotient = division(left, right)
                    value = quotient if op == 25 else left - quotient * right
                push(value)
            elif op == 15:
                push(not pop())
            elif op in (16, 27):
                right, left = pop(), pop()
                charge(2 * (weight(left) + weight(right)))
                if len(left) + len(right) > MAX_ARTIFACT:
                    raise ProfileError("value exceeds stage-0 limit")
                value = left + right
                push(bounded_utf8(value) if op == 16 else value)
            elif op in (17, 29):
                push(len(pop()))
            elif op in (18, 30):
                index, raw = pop(), pop()
                value = raw[index] if 0 <= index < len(raw) else -1
                push(ord(value) if isinstance(value, str) else value)
            elif op in (19, 31):
                end, start, raw = pop(), pop(), pop()
                start = min(max(0, start), len(raw))
                end = min(max(start, end), len(raw))
                charge((end - start) * (4 if isinstance(raw, str) and not raw.isascii() else 1))
                push(raw[start:end])
            elif op == 20:
                value = pop()
                push(("bright" if value else "dim") if type(value) is bool else str(value))
            elif op == 21:
                target, count = args
                if len(callers) + 1 >= frame_limit:
                    raise ProfileError("live call-frame limit exhausted")
                # Argument references transfer to the new frame, in order.
                # Count zero intentionally leaves the whole caller stack intact.
                values = stack[-count:] if count else []
                if count:
                    del stack[-count:]
                callers.append((weave, code, locals_, stack, following))
                weave, code, locals_, stack = frame(target, values)
                if observer is not None:
                    observer.enter(weave.slots)
                del values
                following = 0
            elif op == ATLAS_HOST_CALL:
                if atlas_ports is None:
                    raise ProfileError("Atlas memory ports were not supplied")
                target, count = args
                values = [pop() for _ in range(count)][::-1]
                charge(sum(weight(value) for value in values))
                value = atlas_ports(weaves[target].name, values)
                charge(weight(value))
                push(value)
            elif op == MAKE_RECORD:
                fields = tuple(pop() for _ in args[1:])[::-1]
                payload = sum(weight(field) + 8 for field in fields)
                charge(payload)
                if payload > MAX_ARTIFACT:
                    raise ProfileError("record exceeds stage-0 aggregate payload limit")
                push(RecordValue(args[0], fields, payload))
            elif op == READ_FIELD:
                record = pop()
                if not isinstance(record, RecordValue) or record.schema != args[0]:
                    raise ProfileError("record does not match the verified field schema")
                push(record.fields[args[1]])
            elif op == 22:
                if not pop():
                    following = args[0]
            elif op == 23:
                following = args[0]
            elif op == 28:
                value, raw = pop(), pop()
                charge(len(raw) + 1)
                if len(raw) >= MAX_ARTIFACT:
                    raise ProfileError("Bytes exceeds stage-0 limit")
                push(raw + pack(value, 1))
            elif op in (32, 33):
                raw = pop()
                charge(weight(raw))
                # Text is already admitted at the UTF-8 byte limit.
                push(raw.encode("utf-8") if op == 32 else raw.decode("utf-8"))
            elif op == 34:
                start, needle, raw = pop(), pop(), pop()
                start = min(max(0, start), len(raw))
                charge((len(raw) - start + len(needle)) *
                       (4 if not raw.isascii() or not needle.isascii() else 1))
                push(raw.find(needle, start))
            elif op == 35:
                value = pop()
                if len(value) > 20 or not DECIMAL.fullmatch(value):
                    raise ProfileError("number requires canonical signed Whole text")
                push(whole(int(value)))
            elif op in (36, 37, 42):
                value = pop()
                push(value.to_bytes(8, "little", signed=True) if op == 42 else
                     pack(value, 2 if op == 36 else 4))
            elif op in (38, 39):
                index, raw = pop(), pop()
                width = 2 if op == 38 else 4
                start = index_at(raw, index, width)
                push(int.from_bytes(raw[start:start + width], "little"))
            elif op in (40, 41):
                value, index, raw = pop(), pop(), pop()
                width = 1 if op == 40 else 4
                start = index_at(raw, index, width)
                charge(2 * len(raw))
                push(raw[:start] + pack(value, width) + raw[start + width:])
            elif op == DECLARE_ARENA:
                push(ARENA_OWNER)
            elif op == MAKE_BUFFER:
                push(BufferValue(args[0]))
            elif op == ACCESS_ARENA:
                if locals_[args[0]] is not ARENA_OWNER:
                    raise ProfileError("Arena access has no live owner")
                push(ARENA_ACCESS)
            elif op in (ALLOCATE_BUFFER, APPEND_BUFFER, AT_BUFFER):
                element, destination = args
                argument, buffer = pop(), pop()
                if (arena is None or not isinstance(buffer, BufferValue)
                        or buffer.element != element):
                    raise ProfileError("buffer operation has no matching arena value")
                if op == ALLOCATE_BUFFER:
                    if pop() is not ARENA_ACCESS or buffer.offset is not None:
                        raise ProfileError("allocate requires exclusive access and an unallocated buffer")
                    size = BUFFER_METADATA + argument * buffer.stride
                    success = argument >= 0 and size <= len(arena) - arena_used
                    if success:
                        buffer.offset = arena_used + BUFFER_METADATA
                        buffer.capacity = argument
                        arena_used += size
                    locals_[destination] = buffer
                elif op == APPEND_BUFFER:
                    success = buffer.offset is not None and buffer.length < buffer.capacity
                    if success:
                        start = buffer.offset + buffer.length * buffer.stride
                        end = start + buffer.stride
                        charge(buffer.stride)
                        arena[start:end] = int(argument).to_bytes(
                            buffer.stride, "little", signed=element == 2)
                        buffer.length += 1
                    locals_[destination] = buffer
                else:
                    success = buffer.offset is not None and 0 <= argument < buffer.length
                    if success:
                        start = buffer.offset + argument * buffer.stride
                        charge(buffer.stride)
                        raw = int.from_bytes(arena[start:start + buffer.stride],
                                             "little", signed=element == 2)
                        locals_[destination] = raw if element == 2 else bool(raw)
                push(success)
            elif op == COUNT_BUFFER:
                buffer = pop()
                if not isinstance(buffer, BufferValue) or buffer.offset is None:
                    raise ProfileError("count requires an allocated buffer")
                push(buffer.length)
            else:
                raise ProfileError("unsupported execution instruction")
        except (ProfileError, UnicodeError) as error:
            raise ProfileError(f"{weave.name}+{pc} {opname(op)}: {error}") from None
    raise ProfileError("instruction fuel exhausted")


def forge(compiler, source, *, bundle=False, modules=False,
          atlas_memory_output=False, text_input_output=False, record_values_output=False,
          arena_buffers_output=False, **limits):
    if arena_buffers_output and (bundle or atlas_memory_output or record_values_output):
        raise ProfileError("arena buffer output requires a closed source or module profile")
    if bundle and modules:
        raise ProfileError("bundle and module catalog modes are mutually exclusive")
    if atlas_memory_output and not modules:
        raise ProfileError("Atlas memory output requires the module catalog entry")
    if text_input_output and (atlas_memory_output or (not modules and not record_values_output)):
        raise ProfileError("text input output requires its own catalog or record profile")
    if record_values_output and (bundle or atlas_memory_output):
        raise ProfileError("record output requires ordinary source or a module catalog without Atlas ports")
    if len(source) > MAX_ARTIFACT:
        raise ProfileError("source exceeds stage-0 limit")
    try:
        text = source.decode("utf-8")
    except UnicodeDecodeError:
        raise ProfileError("source is not UTF-8") from None
    weaves, names, _ = verified_program(compiler)
    name = "compile_modules" if modules else "compile_bundle" if bundle else "compile"
    entry = names.get(name)
    if entry is None:
        raise ProfileError(f"missing {name} entry")
    artifact, diagnostics = execute(weaves, entry, (text,), **limits)
    if diagnostics:
        # Guest strings are evidence, not terminal commands or trusted status.
        summary = ascii(diagnostics[:2048].decode("utf-8", errors="replace"))
        if len(diagnostics) > 2048:
            summary += " (truncated)"
        raise ProfileError(f"{name} returned guest diagnostics: {summary}")
    # The checked seed itself always ran on the pure interpreter. The only
    # opt-in concerns verification of the newly emitted application's ABI.
    verified_program(artifact, atlas_ports=atlas_memory_output, text_input_port=text_input_output,
                     record_values=record_values_output, arena_buffers=arena_buffers_output)
    return artifact


def bounded_read(path):
    with path.open("rb") as handle:
        return handle.read(MAX_ARTIFACT + 1)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("compiler", type=Path)
    parser.add_argument("source", type=Path)
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--bundle", action="store_true",
                       help="invoke compile_bundle explicitly; source is an opaque bundle")
    modes.add_argument("--modules", action="store_true",
                       help="invoke compile_modules explicitly; source is an opaque module catalog")
    modes.add_argument("--atlas-memory-modules", action="store_true",
                       help="compile_modules with the explicit Atlas memory output verifier")
    modes.add_argument("--text-input-modules", action="store_true",
                       help="compile_modules with the read-only memory text input verifier")
    parser.add_argument("--arena-buffers", action="store_true",
                        help="verify source or module output in the main-local arena-buffer profile")
    parser.add_argument("--output", type=Path, required=True,
                        help="new path; existing files are never overwritten")
    args = parser.parse_args()
    try:
        artifact = forge(bounded_read(args.compiler), bounded_read(args.source),
                         bundle=args.bundle,
                         modules=args.modules or args.atlas_memory_modules or args.text_input_modules,
                         atlas_memory_output=args.atlas_memory_modules,
                         text_input_output=args.text_input_modules,
                         arena_buffers_output=args.arena_buffers)
        # A failed forge or verification never opens the destination.
        with args.output.open("xb") as output:
            output.write(artifact)
    except (OSError, ProfileError) as error:
        parser.exit(1, f"AETH stage-0 forge refused input: {error}\n")
    print(f"AETH stage-0 wrote {len(artifact)} verified bytes")


if __name__ == "__main__":
    main()
