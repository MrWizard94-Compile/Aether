"""Offline deterministic bounds and credential controls; no model calls."""
import http.client
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

from body_capture import Body, capture_body, evidence_body


class BodyControls(unittest.TestCase):
    def probe(self, reads, final_length, expected, cap=5):
        response = Mock(length=final_length)
        response.read1.side_effect = reads
        sock = Mock()
        with patch("body_capture.time.monotonic", return_value=10):
            self.assertEqual(capture_body(response, sock, cap, 11), expected)
        self.assertTrue(all(call.args[0] <= cap + 1 for call in response.read1.call_args_list))
        return response, sock

    def test_exact_limit_and_truncation(self):
        self.probe([b"ab", b"cde", b""], 0, Body("complete", b"abcde"))
        self.probe([b"abc", b""], 2, Body("truncated", b"abc"))
        self.probe([b"abc", http.client.IncompleteRead(b"d")], None, Body("truncated", b"abcd"))

    def test_limit_timeout_and_read_error_preserve_prior_bytes(self):
        response, _ = self.probe([b"abc", b"def"], 0, Body("limit", b"abcde"))
        self.assertEqual([c.args[0] for c in response.read1.call_args_list], [6, 3])
        self.probe([b"abc", TimeoutError], 2, Body("timeout", b"abc"))
        self.probe([b"abc", ConnectionResetError], 2, Body("read_error", b"abc"))

    def test_remaining_budget_applies_to_each_read_and_late_completion_refused(self):
        response = Mock(length=0)
        response.read1.side_effect = [b"abc", b""]
        sock = Mock()
        with patch("body_capture.time.monotonic", side_effect=[10, 10.5, 10.75, 11.25]):
            self.assertEqual(capture_body(response, sock, 5, 11), Body("timeout", b"abc"))
        self.assertEqual([call.args[0] for call in sock.settimeout.call_args_list], [1, .25])

    def test_sensitive_complete_or_truncated_literal_is_never_returned(self):
        key = b"test-secret"
        self.assertIsNone(evidence_body(Body("complete", b"echo test-secret end"), key))
        self.assertIsNone(evidence_body(Body("timeout", b"echo test-se"), key))
        self.assertEqual(evidence_body(Body("timeout", b"output ok"), key), b"output ok")
        self.assertEqual(evidence_body(Body("complete", b"test"), key), b"test")

    def test_packer_preserves_private_input_and_writes_no_public_output(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            live, fail, publish = [root / n for n in ("live", "fail", "publish")]
            for path in (live, fail, publish):
                path.mkdir()
            original = root / "original.zip"
            command = [sys.executable, "-B", str(Path(__file__).with_name("archive_live.py")),
                       str(live), str(fail), str(original), str(publish), str(root)]
            for path in (live/"retry.partial.http", fail/"reply.PARTIAL.HTTP"):
                with self.subTest(path=path.name):
                    payload = b"private fixture, not for release"
                    path.write_bytes(payload)
                    result = subprocess.run(command, capture_output=True, timeout=10)
                    self.assertNotEqual(result.returncode, 0)
                    self.assertIn(b"private partial reply", result.stderr)
                    self.assertNotIn(payload, result.stderr + result.stdout)
                    self.assertEqual(path.read_bytes(), payload)
                    self.assertFalse(original.exists())
                    self.assertEqual(list(publish.iterdir()), [])
                    path.unlink()
            for n in ("outcomes.json", "admission.json", "text-outcome.json", "semantic-outcome.json"):
                (live/n).write_bytes(b"{}")
            (fail/"failure.json").write_bytes(b"{}")
            subprocess.run(command, capture_output=True, timeout=10, check=True)
            self.assertTrue(original.is_file())
            self.assertTrue((publish/"live-evidence.zip.b64").is_file())

    def test_invalid_cap_does_not_read(self):
        stream = Mock()
        for cap in (0, True, 128 * 1024 * 1024 + 1):
            with self.assertRaises(ValueError):
                capture_body(stream, Mock(), cap, 1)
        stream.read1.assert_not_called()


if __name__ == "__main__":
    unittest.main()
