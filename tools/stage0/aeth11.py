#!/usr/bin/env python3
"""Read the primitive AETH v11 seed profile without Rust, never execute it."""
from __future__ import annotations

import argparse
from collections import Counter
from dataclasses import dataclass
import hashlib
import json
from pathlib import Path
import re

MAX_ARTIFACT = 1_000_000
MAX_FUNCTIONS = 256
MAX_INSTRUCTIONS = 100_000
TYPES = {1: "Text", 2: "Whole", 3: "Truth", 4: "Bytes"}
MODES = {1: "own", 2: "borrow"}
OPS = (
    "", "push_text", "push_whole", "push_truth", "store", "load", "move", "revise",
    "speak", "yield", "sum", "difference", "product", "less", "same", "not",
    "join", "measure", "glyph", "cut", "render", "call", "jump_if_dim",
    "jump", "push_bytes", "quotient", "remainder", "fuse", "append", "extent",
    "octet", "slice", "encode", "decode", "seek", "number", "pack16", "pack32",
    "unpack16", "unpack32", "poke", "poke32", "pack64",
)
NAME = re.compile(rb"[a-z_][a-z0-9_]*\Z")


class ProfileError(ValueError):
    """An artifact is invalid or outside this explicitly smaller profile."""


class Reader:
    def __init__(self, data: bytes, base: int = 0):
        self.data = memoryview(data)
        self.pos = 0
        self.base = base

    def fail(self, message: str):
        raise ProfileError(f"byte {self.base + self.pos}: {message}")

    def take(self, n: int) -> memoryview:
        end = self.pos + n
        if end > len(self.data):
            self.fail("truncated input")
        value = self.data[self.pos:end]
        self.pos = end
        return value

    def u(self, n: int) -> int:
        return int.from_bytes(self.take(n), "little")

    def done(self) -> bool:
        return self.pos == len(self.data)

    def tag(self, allowed, description: str) -> int:
        tag = self.u(1)
        if tag not in allowed:
            self.fail(f"unsupported {description}: {tag}")
        return tag


@dataclass
class Weave:
    name: str
    parameters: tuple[tuple[int, int], ...]  # (type, mode)
    result: int
    locals: tuple[tuple[int, bool], ...]
    code: memoryview
    instructions: dict[int, tuple[int, int, tuple[int, ...]]]
    ops: Counter
    calls: list[tuple[int, int]]  # (function index, argument count)

    @property
    def slots(self):
        return len(self.locals)


def read_code(code: memoryview, base: int, slots: int, instruction_budget: int):
    r = Reader(code, base)
    ops = Counter()
    decoded = {}
    targets = set()
    calls = []
    while not r.done():
        if len(decoded) >= instruction_budget:
            r.fail("artifact exceeds instruction limit")
        offset = r.pos
        operands = ()
        op = r.tag(range(1, len(OPS)), "primitive opcode")
        ops[OPS[op]] += 1
        if op in (1, 24):
            value = r.take(r.u(4))
            if op == 1:
                try:
                    bytes(value).decode("utf-8")
                except UnicodeDecodeError:
                    r.fail("invalid UTF-8 Text constant")
        elif op == 2:
            r.take(8)
        elif op == 3:
            r.tag((0, 1), "Truth constant")
        elif op in (4, 5, 6, 7):
            operands = (r.u(2),)
            if operands[0] >= slots:
                r.fail("local index outside weave")
        elif op == 21:
            operands = (r.u(2), r.u(1))
            calls.append(operands)
        elif op in (22, 23):
            operands = (r.u(4),)
            targets.add(operands[0])
        decoded[offset] = (r.pos, op, operands)
    if not decoded:
        r.fail("empty guest code")
    if not targets <= decoded.keys():
        r.fail("branch target is not an instruction boundary")
    return ops, calls, decoded


def load(data: bytes) -> tuple[list[Weave], dict[str, int]]:
    if len(data) > MAX_ARTIFACT:
        raise ProfileError(f"artifact exceeds stage-0 limit ({MAX_ARTIFACT} bytes)")
    r = Reader(data)
    if r.take(5) != b"AETH\x0b":
        r.fail("only AETH v11 is supported")
    if any(r.take(8)):
        r.fail("arena, record and shape tables must be empty")
    count = r.u(2)
    if not 1 <= count <= MAX_FUNCTIONS:
        r.fail("weave count outside stage-0 limit")
    ordered = []
    by_name = {}
    remaining = MAX_INSTRUCTIONS
    for _ in range(count):
        raw = bytes(r.take(r.u(1)))
        if not NAME.fullmatch(raw):
            r.fail("invalid weave name for this profile")
        name = raw.decode("ascii")
        if name in by_name:
            r.fail("duplicate weave name")
        params = tuple(
            (r.tag(TYPES, "parameter type"), r.tag(MODES, "parameter mode"))
            for _ in range(r.u(1))
        )
        result = r.tag(TYPES, "result type")
        if any(r.take(2)):
            r.fail("only total guest weaves are supported")
        slots = r.u(2)
        locals_ = tuple(
            (r.tag(TYPES, "local type"), bool(r.tag((0, 1), "mutability flag")))
            for _ in range(slots)
        )
        if [t for t, _ in locals_[:len(params)]] != [t for t, _ in params]:
            r.fail("parameter types do not match local slots")
        size = r.u(4)
        base = r.pos
        code = r.take(size)
        ops, calls, instructions = read_code(code, base, slots, remaining)
        remaining -= len(instructions)
        weave = Weave(name, params, result, locals_, code, instructions, ops, calls)
        by_name[name] = len(ordered)
        ordered.append(weave)
    if not r.done():
        r.fail("trailing bytes after weave table")
    for weave in ordered:
        if any(i >= len(ordered) or n != len(ordered[i].parameters) for i, n in weave.calls):
            raise ProfileError(f"{weave.name}: call target or argument count is invalid")

    return ordered, by_name


def inspect(data: bytes) -> dict:
    ordered, by_name = load(data)
    totals = Counter()
    for weave in ordered:
        totals.update(weave.ops)

    def entry(name, params, result):
        root = by_name.get(name)
        if root is None or (ordered[root].parameters, ordered[root].result) != (params, result):
            raise ProfileError(f"missing or incompatible {name} ABI")
        closure = set()
        todo = [root]
        while todo:
            i = todo.pop()
            if i not in closure:
                closure.add(i)
                todo.extend(target for target, _ in ordered[i].calls)
        symbols = sorted({op for i in closure for op in ordered[i].ops})
        return {"weaves": len(closure), "opcodes": symbols, "direct_call_sites": len(ordered[root].calls)}

    entries = {"main": entry("main", (), 2)}
    for symbol in ("compile", "compile_bundle", "compile_modules"):
        if symbol in by_name:
            entries[symbol] = entry(symbol, ((1, 2),), 4)
    return {
        "schema": "aether.stage0.scan/v1", "sha256": hashlib.sha256(data).hexdigest(),
        "weaves": len(ordered), "instruction_count": sum(totals.values()),
        "max_local_slots": max(w.slots for w in ordered), "opcodes": dict(sorted(totals.items())),
        "entrypoints": entries,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("artifact", type=Path)
    args = parser.parse_args()
    try:
        with args.artifact.open("rb") as source:
            report = inspect(source.read(MAX_ARTIFACT + 1))
    except (OSError, ProfileError) as error:
        parser.exit(1, f"AETH stage-0 scan refused input: {error}\n")
    print(json.dumps(report, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
