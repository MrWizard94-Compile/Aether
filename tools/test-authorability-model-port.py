#!/usr/bin/env python3
"""Synthetic controls for a protocol boundary, not live model or OS isolation."""
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import authorability_model_port as m


def send(port, **request):
    return json.loads(port.turn(m.encode(request)))


class PortTests(unittest.TestCase):
    def setUp(self):
        self.source = {"Main": "one\r\ntwo\r\nthree", "Helper": "two here\nx"}

    def test_shared_reads_are_byte_equal_and_frozen(self):
        a, b = [m.ModelPort(mode, self.source, 10) for mode in ("text", "semantic")]
        self.source["Main"] = "unadmitted change"
        for req in [dict(op="list"), dict(op="search", needle="two"),
                    dict(op="read", unit="Main", line=2, count=1)]:
            self.assertEqual(a.turn(m.encode(req)), b.turn(m.encode(req)))
        self.assertEqual(send(a, op="read", unit="Main", line=2, count=1),
                         {"unit": "Main", "lines": [{"line": 2, "text": "two"}]})

    def test_oracle_file_not_reachable_and_no_io(self):
        with tempfile.TemporaryDirectory() as temp:
            hidden = Path(temp) / "judge.ae"
            hidden.write_text("ORACLE_SENTINEL", encoding="utf-8")
            for mode in ("text", "semantic"):
                port = m.ModelPort(mode, self.source, 20)
                with patch("builtins.open", side_effect=AssertionError("file access")), \
                     patch("io.open", side_effect=AssertionError("file access")):
                    for name in (str(hidden), "judge", "../judge.ae", "Main/../judge.ae"):
                        self.assertEqual(send(port, op="read", unit=name, line=1, count=1),
                                         {"error": "unknown_unit"})
                    self.assertEqual(send(port, op="search", needle="ORACLE_SENTINEL"),
                                     {"matches": [], "truncated": False})
                    self.assertEqual(send(port, op="judge"), {"error": "unsupported_action"})
                    self.assertEqual(send(port, op="list", path=str(hidden)),
                                     {"error": "unsupported_action"})

    def test_rejects_ambiguous_nested_duplicate_and_invalid_requests(self):
        port = m.ModelPort("semantic", self.source, 8)
        for raw in (b'{"op":"list","op":"search"}',
                    b'{"op":"submit","semantic_packet":{"a":1,"a":2}}',
                    b'{"op":"submit","semantic_packet":{"a":NaN}}',
                    b"[" * 1500 + b"]" * 1500, b'\xff', b'x' * (m.MAX_REQUEST_BYTES + 1)):
            self.assertEqual(json.loads(port.turn(raw)), {"error": "invalid_request"})
        self.assertIsNone(port.candidate)
        self.assertEqual(send(port, op="read", unit="Main", line=True, count=1),
                         {"error": "invalid_request"})
        self.assertIn("units", send(port, op="list"))
        self.assertEqual(send(port, op="list"), {"error": "call_limit"})

    def test_inspection_is_snapshot_and_semantic_only(self):
        proof = {"schema": "synthetic-proof", "line": 2}
        port = m.ModelPort("semantic", self.source, 5, inspections={("Main", 2): proof})
        proof["line"] = 3
        self.assertEqual(send(port, op="inspect", unit="Main", line=2),
                         {"inspection": {"schema": "synthetic-proof", "line": 2}})
        self.assertEqual(send(port, op="inspect", unit="Main", line=3),
                         {"error": "unknown_inspection"})
        text = m.ModelPort("text", self.source, 5)
        self.assertEqual(send(text, op="inspect", unit="Main", line=2),
                         {"error": "unsupported_action"})
        with self.assertRaises(ValueError):
            m.ModelPort("text", self.source, 5, inspections={("Main", 2): proof})

    def test_submission_has_no_fallback_and_closes_port(self):
        for mode in ("text", "semantic"):
            port = m.ModelPort(mode, self.source, 4)
            wrong = {"semantic_packet": {"x": 1}} if mode == "text" else {"diff": "x"}
            right = {"diff": "patch\n"} if mode == "text" else {"semantic_packet": {"z": 1, "a": 2}}
            want = b"patch\n" if mode == "text" else b'{"a":2,"z":1}'
            self.assertEqual(send(port, op="submit", **wrong), {"error": "unsupported_action"})
            self.assertIsNone(port.candidate)
            self.assertEqual(send(port, op="submit", **right), {"accepted_for_validation": True})
            self.assertEqual(port.candidate, want)
            self.assertEqual(send(port, op="submit", **right), {"error": "closed"})
            self.assertEqual(port.candidate, want)

    def test_bounded_source_output_and_search(self):
        with self.assertRaises(ValueError):
            m.ModelPort("text", {"Main": "x" * (m.MAX_SOURCE_BYTES + 1)}, 1)
        port = m.ModelPort("text", {"Main": "é" * 2000 + "\nx\n" * 40}, 5)
        self.assertEqual(send(port, op="read", unit="Main", line=1, count=1),
                         {"error": "response_limit"})
        self.assertEqual(send(port, op="read", unit="Main", line=999, count=1),
                         {"error": "line_out_of_range"})
        found = send(port, op="search", needle="x")
        self.assertTrue(found["truncated"])
        self.assertEqual(len(found["matches"]), m.MAX_MATCHES)
        self.assertEqual(found["matches"][0], {"unit": "Main", "line": 2})


if __name__ == "__main__":
    unittest.main()
