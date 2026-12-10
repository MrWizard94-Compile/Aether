import json
import unittest

from authorability_operand_codec import MAX_REPLY, OperandCodec, Operation, Symbol, Whole


def example():
    number = Whole(-40, 80)
    symbol = Symbol(("reading", "target", "boundary"))
    return OperandCodec({
        "caller": (Operation("call", ("  bind output <- call policy.demand reading ", number)),),
        "rule": (
            Operation("less", ("  choose less ", symbol, " ", symbol, ":")),
            Operation("not", ("  choose not ", Symbol(("below", "above")), ":")),
        ),
    })


def packet(op="less", arg1="target", arg2="reading", number=23):
    rule = {"op": op, "arg1": arg1}
    if arg2 is not None:
        rule["arg2"] = arg2
    return {"caller": {"op": "call", "arg1": number}, "rule": rule}


def encode(value):
    return json.dumps(value).encode()


class OperandCodecTests(unittest.TestCase):
    def setUp(self):
        self.codec = example()

    def test_two_shapes_and_ordered_operands(self):
        got = self.codec.decode(encode(packet()))
        self.assertEqual(got, {"caller": "  bind output <- call policy.demand reading 23",
                               "rule": "  choose less target reading:"})
        other = self.codec.decode(encode(packet("not", "below", None, -40)))
        self.assertEqual(other["rule"], "  choose not below:")
        self.assertTrue(other["caller"].endswith(" -40"))
        flipped = self.codec.decode(encode(packet(arg1="reading", arg2="target", number=80)))
        self.assertEqual(flipped["rule"], "  choose less reading target:")
        self.assertTrue(flipped["caller"].endswith(" 80"))

    def test_allows_well_formed_but_incorrect_business_behavior(self):
        wrong = self.codec.decode(encode(packet(arg1="reading", arg2="reading", number=0)))
        self.assertEqual(wrong["rule"], "  choose less reading reading:")
        self.assertTrue(wrong["caller"].endswith(" 0"))

    def test_rejects_invalid_operands(self):
        for value in (True, 23.0, "23", 81, -41, [], {}):
            with self.subTest(value=value), self.assertRaises(ValueError):
                self.codec.decode(encode(packet(number=value)))
        for value in ("Reading", "not below", "reading\n", "réading", "file.ae", []):
            with self.subTest(symbol=value), self.assertRaises(ValueError):
                self.codec.decode(encode(packet(arg1=value)))

    def test_rejects_wrong_envelope_and_operation_specific_fields(self):
        extraneous = packet()
        extraneous["arm"] = "semantic"
        for value in ([], None, {"caller": packet()["caller"]}, extraneous,
                      packet("not", "below"), packet("less", "target", None),
                      packet("whole_statement"), packet(op=[])):
            with self.subTest(value=value), self.assertRaises(ValueError):
                self.codec.decode(encode(value))

    def test_rejects_ambiguous_or_unbounded_json(self):
        for raw in (b"", b" " * (MAX_REPLY + 1), b"\xff", b"NaN", b"[" * 1100,
                    b'{"caller":{},"caller":{}}',
                    b'{"caller":{"op":"call","arg1":23,"arg1":27},"rule":{}}',
                    encode(packet()) + b"{}"):
            with self.subTest(start=raw[:24]), self.assertRaises(ValueError):
                self.codec.decode(raw)

    def test_schema_is_closed_and_rebuilt(self):
        schema = self.codec.schema()
        self.assertFalse(schema["additionalProperties"])
        caller = schema["properties"]["caller"]
        self.assertEqual(caller["required"], ["op", "arg1"])
        self.assertEqual(caller["properties"]["arg1"],
                         {"type": "integer", "minimum": -40, "maximum": 80})
        for option in schema["properties"]["rule"]["anyOf"]:
            self.assertFalse(option["additionalProperties"])
        schema["properties"].clear()
        self.assertEqual(set(self.codec.schema()["properties"]), {"caller", "rule"})

    def test_refuses_malformed_fixture_contracts(self):
        for limits in ((True, 0), (1, 0), (-2**63-1, 80)):
            with self.subTest(limits=limits), self.assertRaises(ValueError):
                Whole(*limits)
        with self.assertRaises(ValueError):
            Symbol(("same", "same"))
        with self.assertRaises(ValueError):
            Operation("anything", ("A\nline ", Whole(0, 1)))
        op = Operation("same", ("no-op ", Whole(0, 1)))
        with self.assertRaises(ValueError):
            OperandCodec({"rule": (op, op)})

    def test_bad_reply_has_no_state_or_arm_fallback(self):
        good = encode(packet())
        first = self.codec.decode(good)
        first.clear()
        with self.assertRaises(ValueError):
            self.codec.decode(encode({"rule": "choose less target reading:"}))
        self.assertEqual(set(self.codec.decode(good)), {"caller", "rule"})


if __name__ == "__main__":
    unittest.main()
