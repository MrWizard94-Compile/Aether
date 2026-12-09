"""Deterministic controls for the matched navigation contract; no inference."""
import json
import unittest

from shared_authoring_navigation import MAX_SOURCE_BYTES, SourceView


class NavigationTests(unittest.TestCase):
    def test_recovers_observed_zero_start_without_shortening_the_count(self):
        view = SourceView({"rules.ae": "export weave replay\ncall replay\nstop"})
        unit = view.list()["units"][0]["unit"]
        rejected = view.read(unit, 0, 10)
        self.assertEqual((rejected["field"], rejected["minimum"]), ("start", 1))
        self.assertEqual(view.read(unit, rejected["minimum"], 10)["lines"][0],
                         {"line": 1, "text": "export weave replay"})
        self.assertEqual(view.read(unit, 1, 50)["field"], "count")

    def test_handles_do_not_remap_across_snapshots(self):
        mapping = {"z.ae": "one", "a.ae": "two"}
        first = SourceView(mapping)
        same = SourceView(dict(reversed(list(mapping.items()))))
        self.assertEqual(first.list(), same.list())
        unit = first.list()["units"][0]["unit"]
        mapping["a.ae"] = "changed"
        self.assertEqual(first.read(unit, 1, 1)["lines"][0]["text"], "two")
        self.assertEqual(SourceView(mapping).read(unit, 1, 1)["field"], "unit")
        self.assertEqual(first.read([], 1, 1)["status"], "invalid_unit")
        self.assertEqual(first.read(unit, True, 1)["status"], "invalid_start")
        self.assertEqual(first.read(unit, 1, True)["status"], "invalid_count")

    def test_limits_escaped_utf8_and_never_clips_a_returned_line(self):
        line = "é" * 400
        view = SourceView({"a.ae": line + "\n" + line + "\nlast"})
        unit = view.list()["units"][0]["unit"]
        result = view.read(unit, 1, 3)
        self.assertTrue(result["window_truncated"])
        self.assertEqual(result["next_start"], 2)
        self.assertEqual(result["lines"], [{"line": 1, "text": line}])
        self.assertLessEqual(len(json.dumps(result["lines"], separators=(",", ":")).encode()),
                             MAX_SOURCE_BYTES)
        blocked = SourceView({"a.ae": "a" * 3000 + "\nnext"})
        unit = blocked.list()["units"][0]["unit"]
        self.assertEqual(blocked.read(unit, 1, 1)["status"], "line_too_large")
        self.assertIsNone(blocked.read(unit, 2, 1)["next_start"])

    def test_empty_unit_is_distinct_from_bad_handle(self):
        view = SourceView({"a.ae": ""})
        unit = view.list()["units"][0]["unit"]
        self.assertEqual(view.read(unit, 1, 12)["status"], "empty_unit")
        self.assertEqual(view.read("a.ae", 1, 12)["status"], "invalid_unit")


if __name__ == "__main__":
    unittest.main()
