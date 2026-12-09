"""In-memory model-facing port. No I/O, writer, scorer, or model runner."""
import json
import re


MAX_UNITS = 32
MAX_SOURCE_BYTES = 262_144
MAX_REQUEST_BYTES = 16_384
MAX_RESPONSE_BYTES = 8192
MAX_READ_LINES = 25
MAX_MATCHES = 20
UNIT = re.compile(r"[A-Za-z][A-Za-z0-9_-]{0,47}\Z")
MODES = {"text", "semantic"}


def unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate key")
        result[key] = value
    return result


def refuse_constant(_):
    raise ValueError("non-JSON constant")


def encode(value):
    return json.dumps(value, ensure_ascii=True, allow_nan=False,
                      separators=(",", ":"), sort_keys=True).encode("ascii")


class ModelPort:
    """A fresh port per trial. Host constructs the source map; model sends bytes."""

    def __init__(self, mode, source, call_limit, *, inspections=None):
        if (mode not in MODES or type(call_limit) is not int
                or not 1 <= call_limit <= 256 or type(source) is not dict
                or not 1 <= len(source) <= MAX_UNITS):
            raise ValueError("invalid trial configuration")
        size = 0
        self._units = {}
        for name, body in source.items():
            if type(name) is not str or not UNIT.fullmatch(name) or type(body) is not str:
                raise ValueError("invalid admitted source")
            size += len(body.encode("utf-8"))
            if size > MAX_SOURCE_BYTES:
                raise ValueError("admitted source exceeds bound")
            # Use the language's physical line conventions, not Unicode paragraph breaks.
            self._units[name] = tuple(body.replace("\r\n", "\n").split("\n"))
        self._inspections = {}
        if inspections is not None:
            if mode != "semantic" or type(inspections) is not dict or len(inspections) > 64:
                raise ValueError("invalid inspection admission")
            for key, proof in inspections.items():
                if type(key) is not tuple or len(key) != 2 or type(key[0]) is not str:
                    raise ValueError("invalid inspection selector")
                name, line = key
                if (name not in self._units or type(line) is not int
                        or not 1 <= line <= len(self._units[name]) or type(proof) is not dict):
                    raise ValueError("invalid inspection proof")
                wire = encode({"inspection": proof})
                if len(wire) > MAX_RESPONSE_BYTES:
                    raise ValueError("admitted inspection exceeds response bound")
                self._inspections[key] = wire
        self._mode = mode
        self._remaining = call_limit
        self._candidate = None

    @property
    def candidate(self):
        """Host-only immutable bytes in the format accepted for this arm."""
        return self._candidate

    def turn(self, raw):
        if self._candidate is not None:
            return encode({"error": "closed"})
        if self._remaining == 0:
            return encode({"error": "call_limit"})
        self._remaining -= 1  # Bad input counts too.
        if type(raw) is not bytes or len(raw) > MAX_REQUEST_BYTES:
            return encode({"error": "invalid_request"})
        try:
            req = json.loads(raw.decode("utf-8"), object_pairs_hook=unique_object,
                             parse_constant=refuse_constant)
            if type(req) is not dict or type(req.get("op")) is not str:
                raise ValueError("invalid request")
            answer = encode(self._dispatch(req))
        except (ValueError, RecursionError):
            return encode({"error": "invalid_request"})
        if len(answer) > MAX_RESPONSE_BYTES:
            return encode({"error": "response_limit"})
        return answer

    def _dispatch(self, req):
        op = req["op"]
        if op == "list" and req.keys() == {"op"}:
            return {"units": [{"unit": n, "lines": len(self._units[n])}
                              for n in sorted(self._units)]}
        if op == "read" and req.keys() == {"op", "unit", "line", "count"}:
            name, first, count = req["unit"], req["line"], req["count"]
            if (type(name) is not str or type(first) is not int
                    or type(count) is not int or first < 1 or not 1 <= count <= MAX_READ_LINES):
                raise ValueError("invalid read")
            lines = self._units.get(name)
            if lines is None:
                return {"error": "unknown_unit"}
            if first > len(lines):
                return {"error": "line_out_of_range"}
            return {"unit": name, "lines": [{"line": n, "text": lines[n - 1]}
                                           for n in range(first, min(first + count, len(lines) + 1))]}
        if op == "search" and req.keys() == {"op", "needle"}:
            needle = req["needle"]
            if type(needle) is not str or not 1 <= len(needle) <= 128 or "\n" in needle:
                raise ValueError("invalid search")
            matches = []
            for name in sorted(self._units):
                for number, line in enumerate(self._units[name], 1):
                    if needle in line:
                        if len(matches) == MAX_MATCHES:
                            return {"matches": matches, "truncated": True}
                        matches.append({"unit": name, "line": number})
            return {"matches": matches, "truncated": False}
        if (op == "inspect" and self._mode == "semantic"
                and req.keys() == {"op", "unit", "line"}):
            if type(req["unit"]) is not str or type(req["line"]) is not int or req["line"] < 1:
                raise ValueError("invalid inspection")
            proof = self._inspections.get((req["unit"], req["line"]))
            return json.loads(proof) if proof is not None else {"error": "unknown_inspection"}
        packet_kind = {"text": "diff", "semantic": "semantic_packet"}[self._mode]
        if op == "submit" and req.keys() == {"op", packet_kind}:
            value = req[packet_kind]
            if packet_kind == "diff" and type(value) is str and value.strip():
                self._candidate = value.encode("utf-8")
            elif packet_kind == "semantic_packet" and type(value) is dict and value:
                self._candidate = encode(value)
            else:
                raise ValueError("invalid submission")
            return {"accepted_for_validation": True}
        return {"error": "unsupported_action"}
