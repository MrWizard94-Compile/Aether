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
MAKE_RECORD, READ_FIELD = 43, 44
ARENA, BUFFER_WHOLE, BUFFER_TRUTH = 6, 7, 8
DECLARE_ARENA, MAKE_BUFFER, ACCESS_ARENA, ALLOCATE_BUFFER, APPEND_BUFFER, AT_BUFFER, COUNT_BUFFER = (
    45, 46, 47, 48, 49, 50, 52
)
BUFFER_TYPES = {2: BUFFER_WHOLE, 3: BUFFER_TRUTH}
BUFFER_OPS = {DECLARE_ARENA: "arena", MAKE_BUFFER: "buffer", ACCESS_ARENA: "access",
              ALLOCATE_BUFFER: "allocate", APPEND_BUFFER: "buffer_append",
              AT_BUFFER: "buffer_at", COUNT_BUFFER: "buffer_count"}
MAX_ARENA = 1_000_000
RECORD_BASE = 256
MAX_RECORDS, MAX_RECORD_FIELDS = 256, 64
ATLAS_HOST_CALL = 65
ATLAS_HOST_SIGNATURES = {
    "read_text": (((1, 2),), 1),
    "write_text": (((1, 2), (1, 2)), 2),
}
NAME = re.compile(rb"[a-z_][a-z0-9_]*\Z")
SPECIAL_OPS = {ATLAS_HOST_CALL: "atlas_host_call", MAKE_RECORD: "make_record",
               READ_FIELD: "field", **BUFFER_OPS}


def opname(op):
    if op in SPECIAL_OPS:
        return SPECIAL_OPS[op]
    return OPS[op]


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

    host: bool = False
    arena_bytes: int = 0

    @property
    def slots(self):
        return len(self.locals)


def read_code(code: memoryview, base: int, slots: int, instruction_budget: int, atlas_ports=False, records=(),
              arena_buffers=False):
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
        op = r.u(1)
        if op == ATLAS_HOST_CALL and atlas_ports:
            ops[opname(op)] += 1
        elif op in (MAKE_RECORD, READ_FIELD) and records:
            ops[opname(op)] += 1
        elif op in BUFFER_OPS and arena_buffers:
            ops[opname(op)] += 1
        elif 1 <= op < len(OPS):
            ops[OPS[op]] += 1
        else:
            r.fail(f"unsupported primitive opcode: {op}")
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
        elif op in (21, ATLAS_HOST_CALL):
            operands = (r.u(2), r.u(1))
            calls.append(operands)
        elif op in (MAKE_RECORD, READ_FIELD):
            schema = r.u(2)
            if schema >= len(records):
                r.fail("record instruction references an unknown schema")
            if op == MAKE_RECORD:
                operands = (schema + RECORD_BASE, *records[schema])
            else:
                field = r.u(1)
                if field >= len(records[schema]):
                    r.fail("record instruction references an unknown field")
                operands = (schema + RECORD_BASE, field, records[schema][field])
        elif op in (MAKE_BUFFER, ALLOCATE_BUFFER, APPEND_BUFFER, AT_BUFFER):
            operands = (r.tag(BUFFER_TYPES, "buffer element type"),)
            if op != MAKE_BUFFER:
                operands += (r.u(2),)
                if operands[1] >= slots:
                    r.fail("buffer destination outside weave")
        elif op == ACCESS_ARENA:
            operands = (r.u(2),)
            if operands[0] >= slots:
                r.fail("arena access local outside weave")
        elif op in (22, 23):
            operands = (r.u(4),)
            targets.add(operands[0])
        decoded[offset] = (r.pos, op, operands)
    if not decoded:
        r.fail("empty guest code")
    if not targets <= decoded.keys():
        r.fail("branch target is not an instruction boundary")
    return ops, calls, decoded


def load(data: bytes, *, atlas_ports=False, text_input_port=False, record_values=False,
         arena_buffers=False) -> tuple[list[Weave], dict[str, int]]:
    if arena_buffers and (atlas_ports or record_values):
        raise ProfileError("arena buffers require the closed resource profile")
    if atlas_ports and text_input_port:
        raise ProfileError("memory port profiles are mutually exclusive")
    host_signatures = (
        ATLAS_HOST_SIGNATURES if atlas_ports else
        {"read_text": ATLAS_HOST_SIGNATURES["read_text"]} if text_input_port else {}
    )
    if len(data) > MAX_ARTIFACT:
        raise ProfileError(f"artifact exceeds stage-0 limit ({MAX_ARTIFACT} bytes)")
    r = Reader(data)
    if r.take(5) != b"AETH\x0b":
        r.fail("only AETH v11 is supported")
    arena_bytes = r.u(4)
    if arena_buffers and not 1 <= arena_bytes <= MAX_ARENA:
        r.fail("arena budget outside resource profile")
    if arena_bytes and not arena_buffers:
        r.fail("arena, record and shape tables must be empty in the primitive profile")
    record_count = r.u(2)
    if (record_count and not record_values) or record_count > MAX_RECORDS:
        r.fail("record table is outside the enabled profile")
    records = []
    record_names = set()
    for _ in range(record_count):
        name = bytes(r.take(r.u(1)))
        if not NAME.fullmatch(name) or name in record_names:
            r.fail("invalid or duplicate record name")
        record_names.add(name)
        fields = []
        field_names = set()
        field_count = r.u(1)
        if not 1 <= field_count <= MAX_RECORD_FIELDS:
            r.fail("record field count is outside stage-0 limits")
        for _ in range(field_count):
            field = bytes(r.take(r.u(1)))
            if not NAME.fullmatch(field) or field in field_names:
                r.fail("invalid or duplicate record field name")
            field_names.add(field)
            fields.append(r.tag(TYPES, "record field type"))
        records.append(tuple(fields))
    if r.u(2):
        r.fail("arena, record and shape tables must be empty in the primitive profile")

    def type_tag(description, resource_local=False):
        allowed = (*TYPES, 5) if records else tuple(TYPES)
        if resource_local:
            allowed += (ARENA, BUFFER_WHOLE, BUFFER_TRUTH)
        tag = r.tag(allowed, description)
        if tag != 5:
            return tag
        index = r.u(2)
        if index >= len(records):
            r.fail("record type reference is outside schema table")
        return RECORD_BASE + index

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
            (type_tag("parameter type"), r.tag(MODES, "parameter mode"))
            for _ in range(r.u(1))
        )
        result = type_tag("result type")
        effect, kind = r.take(2)
        if effect or kind not in ((0, 1) if host_signatures else (0,)):
            r.fail("only total guest weaves are supported")
        if kind and host_signatures.get(name) != (params, result):
            r.fail("unsupported memory port signature" if text_input_port else "unsupported Atlas memory port signature")
        resource_main = arena_buffers and name == "main"
        slots = r.u(2)
        locals_ = tuple(
            (type_tag("local type", resource_main), bool(r.tag((0, 1), "mutability flag")))
            for _ in range(slots)
        )
        if [t for t, _ in locals_[:len(params)]] != [t for t, _ in params]:
            r.fail("parameter types do not match local slots")
        size = r.u(4)
        base = r.pos
        code = r.take(size)
        if kind:
            if size or locals_ != tuple((tag, False) for tag, _ in params):
                r.fail("invalid memory port locals or guest code" if text_input_port else "invalid Atlas port locals or guest code")
            ops, calls, instructions = Counter(), [], {}
        else:
            ops, calls, instructions = read_code(code, base, slots, remaining,
                                                 bool(host_signatures), records, resource_main)
        remaining -= len(instructions)
        weave = Weave(name, params, result, locals_, code, instructions, ops, calls,
                      bool(kind), arena_bytes if resource_main else 0)
        by_name[name] = len(ordered)
        ordered.append(weave)
    if not r.done():
        r.fail("trailing bytes after weave table")
    for weave in ordered:
        for _, op, args in weave.instructions.values():
            if op not in (21, ATLAS_HOST_CALL):
                continue
            idx, count = args
            if idx >= len(ordered) or count != len(ordered[idx].parameters):
                raise ProfileError(f"{weave.name}: call target or argument count is invalid")
            if ordered[idx].host != (op == ATLAS_HOST_CALL):
                raise ProfileError(f"{weave.name}: host/guest call kind mismatch")
            if op == ATLAS_HOST_CALL and weave.name != "main":
                raise ProfileError("only main may call text input" if text_input_port else "only Atlas main may call memory ports")
    if host_signatures and {w.name for w in ordered if w.host} != host_signatures.keys():
        raise ProfileError("expected exact read_text input port" if text_input_port else "expected both exact Atlas memory ports")

    return ordered, by_name


def code_dimensions(weaves):
    """Static encoded sizes. Count each weave once per call closure."""
    sizes = {"text": 0, "bytes": 0}
    totals = dict(sizes)
    slots = count = encoded = 0
    for weave in weaves:
        slots = max(slots, weave.slots)
        count += len(weave.instructions)
        for pc, (end, op, _) in weave.instructions.items():
            encoded += end - pc
            if op in (1, 24):
                kind = "text" if op == 1 else "bytes"
                size = end - pc - 5
                sizes[kind] = max(sizes[kind], size)
                totals[kind] += size
    return {"max_local_slots": slots, "instruction_count": count, "code_bytes": encoded,
            "largest_literal_bytes": sizes, "total_literal_bytes": totals}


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
        return {"weaves": len(closure), "opcodes": symbols, "direct_call_sites": len(ordered[root].calls),
                **code_dimensions(ordered[i] for i in closure)}

    entries = {"main": entry("main", (), 2)}
    for symbol in ("compile", "compile_bundle", "compile_modules"):
        if symbol in by_name:
            entries[symbol] = entry(symbol, ((1, 2),), 4)
    return {
        "schema": "aether.stage0.scan/v1", "sha256": hashlib.sha256(data).hexdigest(),
        "weaves": len(ordered), "artifact_bytes": len(data), **code_dimensions(ordered),
        "opcodes": dict(sorted(totals.items())),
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
