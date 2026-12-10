"""Shared, offline research codec for preadmitted statement slots.

No source lookup, validation oracle, writer, repair, or execution. Rules come
from the fixture author, not from a model reply.
"""
from dataclasses import dataclass
import json
import re

from authorability_model_port import unique_object, refuse_constant

MAX_REPLY = 4096
MAX_SLOTS = 8
MAX_OPERANDS = 4
WHOLE_MIN = -(2**63)
WHOLE_MAX = 2**63 - 1
NAME = re.compile(r"[A-Za-z][A-Za-z0-9_]{0,47}\Z")
LITERAL = re.compile(r"[A-Za-z0-9_.:<> -]{1,96}\Z")


@dataclass(frozen=True)
class Whole:
    lower: int
    upper: int

    def __post_init__(self):
        if (type(self.lower) is not int or type(self.upper) is not int
                or not WHOLE_MIN <= self.lower <= self.upper <= WHOLE_MAX):
            raise ValueError("invalid Whole range")

    def schema(self):
        return {"type": "integer", "minimum": self.lower, "maximum": self.upper}

    def render(self, value):
        if type(value) is not int or not self.lower <= value <= self.upper:
            raise ValueError("invalid Whole operand")
        return str(value)


@dataclass(frozen=True)
class Symbol:
    names: tuple[str, ...]

    def __post_init__(self):
        if (type(self.names) is not tuple or not 1 <= len(self.names) <= 16
                or any(type(n) is not str or not NAME.fullmatch(n) for n in self.names)
                or len(set(self.names)) != len(self.names)):
            raise ValueError("invalid symbol set")

    def schema(self):
        return {"type": "string", "enum": list(self.names)}

    def render(self, value):
        if type(value) is not str or value not in self.names:
            raise ValueError("invalid symbol operand")
        return value


@dataclass(frozen=True)
class Operation:
    name: str
    template: tuple[str | Whole | Symbol, ...]

    def __post_init__(self):
        if type(self.name) is not str or not NAME.fullmatch(self.name):
            raise ValueError("invalid operation name")
        if (type(self.template) is not tuple or not 1 <= len(self.template) <= 12
                or any(not (type(part) is str and LITERAL.fullmatch(part))
                       and type(part) not in (Whole, Symbol) for part in self.template)
                or not 1 <= len(self.operands()) <= MAX_OPERANDS):
            raise ValueError("invalid operation template")

    def operands(self):
        return tuple(part for part in self.template if type(part) is not str)

    def schema(self):
        properties = {"op": {"type": "string", "enum": [self.name]}}
        properties.update({f"arg{i}": part.schema() for i, part in enumerate(self.operands(), 1)})
        return closed_object(properties)

    def render(self, value):
        if type(value) is not dict or value.keys() != self.schema()["properties"].keys():
            raise ValueError("wrong operation fields")
        i = 0
        output = []
        for part in self.template:
            if type(part) is str:
                output.append(part)
            else:
                i += 1
                output.append(part.render(value[f"arg{i}"]))
        return "".join(output)


def closed_object(properties):
    return {"type": "object", "properties": properties,
            "required": list(properties), "additionalProperties": False}


class OperandCodec:
    """Render one closed reply into a new slot-to-statement map for either arm."""

    def __init__(self, slots):
        if type(slots) is not dict or not 1 <= len(slots) <= MAX_SLOTS:
            raise ValueError("wrong number of slots")
        self._slots = {}
        for name, ops in slots.items():
            if (type(name) is not str or not NAME.fullmatch(name)
                    or type(ops) is not tuple or not 1 <= len(ops) <= 8
                    or any(type(op) is not Operation for op in ops)
                    or len({op.name for op in ops}) != len(ops)):
                raise ValueError("invalid slot")
            self._slots[name] = {op.name: op for op in ops}

    def schema(self):
        props = {}
        for name, ops in self._slots.items():
            choices = [op.schema() for op in ops.values()]
            props[name] = choices[0] if len(choices) == 1 else {"anyOf": choices}
        return closed_object(props)

    def decode(self, raw):
        if type(raw) is not bytes or not 1 <= len(raw) <= MAX_REPLY:
            raise ValueError("reply must be bounded bytes")
        try:
            request = json.loads(raw.decode("utf-8"), object_pairs_hook=unique_object,
                                 parse_constant=refuse_constant)
        except RecursionError as exc:
            raise ValueError("invalid JSON depth") from exc
        if type(request) is not dict or request.keys() != self._slots.keys():
            raise ValueError("wrong slot fields")
        mapped = {}
        for name, operations in self._slots.items():
            entry = request[name]
            if type(entry) is not dict or type(entry.get("op")) is not str:
                raise ValueError("missing operation")
            op = operations.get(entry["op"])
            if op is None:
                raise ValueError("unknown operation")
            mapped[name] = op.render(entry)
        return mapped
