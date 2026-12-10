"""Offline codec integration on the already exposed public thermostat fixture."""
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent / "thermostat-compact-preflight"),
                str(HERE.parents[2] / "tools")]
from authorability_operand_codec import OperandCodec, Operation, Symbol, Whole
import preflight as p

whole = Whole(-60, 90)
symbol = Symbol(("boundary", "reading", "target"))
codec = OperandCodec({
    "caller": (Operation("call", ("  bind cooling <- call policy.cooling reading ", whole)),),
    "rule": (
        Operation("less", ("  choose less ", symbol, " ", symbol, ":")),
        Operation("not", ("  choose not ", Symbol(("below",)), ":")),
        Operation("less_literal", ("  choose less ", whole, " ", symbol, ":")),
    ),
})

p.dump("structured-schema.json", codec.schema())
results = {}
for label, op, lhs, rhs, expected in (
    ("inclusive", "less", "boundary", "reading", True),
    ("logical", "not", "below", None, True),
    ("hardcoded", "less_literal", 22, "reading", False),
):
    rule = {"op": op, "arg1": lhs}
    if rhs is not None:
        rule["arg2"] = rhs
    candidate = {"caller": {"op": "call", "arg1": 23}, "rule": rule}
    raw = (json.dumps(candidate, sort_keys=True, separators=(",", ":")) + "\n").encode("ascii")
    (p.OUT / (label + "-reply.json")).write_bytes(raw)
    replacements = codec.decode(raw)
    edits = {p.MAIN: replacements["caller"], p.LIB: replacements["rule"]}
    p.dump(label + "-decoded.json", edits)
    for arm in ("text", "semantic"):
        attempt = f"{label}-{arm}"
        results[attempt] = p.grade(attempt, p.make_tree(attempt, edits, arm))
        value = results[attempt]
        assert (value["wrong_app"] + value["wrong_helper"] == 0) is expected, attempt
        if label == "hardcoded":
            assert value["wrong_app"] == 0 and value["wrong_helper"] > 0, attempt
    assert results[label + "-text"] == results[label + "-semantic"], label
p.dump("structured-controls.json", results)
print(json.dumps(results, sort_keys=True))
