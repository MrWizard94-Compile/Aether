#!/usr/bin/env python3
"""Forge one primitive AETH v11 source with a verified, call-free compile weave."""
import argparse
from pathlib import Path
import re

from aeth11 import MAX_ARTIFACT, OPS, ProfileError
from verify_primitive import verified_program

MAX_FUEL = 100_000_000
MAX_WORK = 32 * 1024**3  # conservative aggregate bytes scanned/copied
MAX_LIVE = 32 * 1024**2  # conservative charged stack/local/output payload
MAX_DIAGNOSTICS = 64 * 1024
MIN_WHOLE = -(1 << 63)
MAX_WHOLE = (1 << 63) - 1
DECIMAL = re.compile(r"0|-?[1-9][0-9]{0,18}", re.ASCII)


def weight(value):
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


def execute(weave, source, *, fuel=MAX_FUEL, work=MAX_WORK, live_limit=MAX_LIVE):
    if weave.calls:
        raise ProfileError("compile execution currently requires a call-free weave")
    # Restore literals once from the verified wire plan, not on every loop.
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
    locals_ = [None] * weave.slots
    locals_[0] = source
    stack, spoken = [], bytearray()
    live = weight(source)
    if live > live_limit:
        raise ProfileError("live payload budget exhausted")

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

    def pop():
        value = stack.pop()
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
                return stack[-1], bytes(spoken)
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
            else:
                raise ProfileError("unsupported execution instruction")
        except (ProfileError, UnicodeError) as error:
            raise ProfileError(f"{weave.name}+{pc} {OPS[op]}: {error}") from None
    raise ProfileError("instruction fuel exhausted")


def forge(compiler, source, **limits):
    if len(source) > MAX_ARTIFACT:
        raise ProfileError("source exceeds stage-0 limit")
    try:
        text = source.decode("utf-8")
    except UnicodeDecodeError:
        raise ProfileError("source is not UTF-8") from None
    weaves, names, _ = verified_program(compiler)
    entry = names.get("compile")
    if entry is None:
        raise ProfileError("missing compile entry")
    artifact, diagnostics = execute(weaves[entry], text, **limits)
    if diagnostics:
        # Guest strings are evidence, not terminal commands or trusted status.
        summary = ascii(diagnostics[:2048].decode("utf-8", errors="replace"))
        if len(diagnostics) > 2048:
            summary += " (truncated)"
        raise ProfileError(f"compile returned guest diagnostics: {summary}")
    verified_program(artifact)
    return artifact


def bounded_read(path):
    with path.open("rb") as handle:
        return handle.read(MAX_ARTIFACT + 1)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("compiler", type=Path)
    parser.add_argument("source", type=Path)
    parser.add_argument("--output", type=Path, required=True,
                        help="new path; existing files are never overwritten")
    args = parser.parse_args()
    try:
        artifact = forge(bounded_read(args.compiler), bounded_read(args.source))
        # A failed forge or verification never opens the destination.
        with args.output.open("xb") as output:
            output.write(artifact)
    except (OSError, ProfileError) as error:
        parser.exit(1, f"AETH stage-0 forge refused input: {error}\n")
    print(f"AETH stage-0 wrote {len(artifact)} verified bytes")


if __name__ == "__main__":
    main()
