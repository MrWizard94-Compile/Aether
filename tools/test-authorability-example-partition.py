"""Synthetic receipt tests; no Aether runtime or model calls."""
import copy
import json
import unittest

from authorability_example_partition import encode, verify_partition


def fixture():
    # Desired operation is deliberately simple: step size comes from a caller.
    rows = []
    for surface in ("app", "library"):
        for split, first in (("public", 1), ("scored", 10)):
            for index in (first, first+1):
                expected = 3 * index
                rows.append({"surface": surface, "split": split, "args": [index], "expected": expected,
                             "outputs": {"reference": expected, "baseline": index,
                                         "hardcoded": 3, "wrong": -expected}})
    return {"schema": "aether.public-example-audit/v1", "arity": {"app": 1, "library": 1},
            "probes": rows}


class PartitionTests(unittest.TestCase):
    def setUp(self):
        self.data = fixture()

    def verify(self):
        return verify_partition(encode(self.data))

    def test_does_not_release_scored_arguments_or_control_observations(self):
        public, report = self.verify()
        view = json.loads(public)
        self.assertEqual(len(view["examples"]), 4)
        for row in view["examples"]:
            self.assertIn(row["args"], ([1], [2]))
            self.assertEqual(set(row), {"surface","args","expected"})
        self.assertEqual(report["control_misses"]["library"]["public"]["hardcoded"], 1)
        self.assertEqual(report["control_misses"]["library"]["scored"]["hardcoded"], 2)

    def test_public_order_is_canonical_and_input_receipt_is_exact(self):
        one, report = self.verify()
        self.data["probes"].reverse()
        two, rewritten = self.verify()
        self.assertEqual(one, two)
        self.assertEqual(report["public_sha256"], rewritten["public_sha256"])
        self.assertNotEqual(report["input_sha256"], rewritten["input_sha256"])

    def test_duplicate_inputs_are_refused_across_splits(self):
        self.data["probes"][2]["args"] = [1]
        with self.assertRaisesRegex(ValueError, "duplicate"):
            self.verify()

    def test_controls_have_to_fail_in_each_split(self):
        for label in ("baseline","hardcoded","wrong"):
            for split in ("public","scored"):
                with self.subTest(label=label,split=split):
                    self.data = fixture()
                    for row in self.data["probes"]:
                        if row["split"] == split:
                            row["outputs"][label] = row["expected"]
                    with self.assertRaisesRegex(ValueError, f"{split} probes miss {label}"):
                        self.verify()

    def test_rejects_wrong_reference_and_extra_or_missing_fields(self):
        original = self.data
        for bad in (lambda r: r["outputs"].update(reference=1),
                    lambda r: r["outputs"].update(unregistered=0),
                    lambda r: r["outputs"].pop("wrong"),
                    lambda r: r.update(extra=0)):
            self.data = copy.deepcopy(original)
            bad(self.data["probes"][0])
            with self.assertRaises(ValueError):
                self.verify()

    def test_rejects_bool_float_and_non_whole(self):
        for value in (True, 3.0, "3", None, 2**63, -(2**63)-1):
            with self.subTest(value=value):
                self.data = fixture()
                self.data["probes"][0]["args"] = [value]
                with self.assertRaisesRegex(ValueError, "Whole"):
                    self.verify()

    def test_requires_both_splits_on_every_declared_surface(self):
        self.data["probes"].pop(0)
        with self.assertRaisesRegex(ValueError, "each surface"):
            self.verify()

    def test_bad_encoding_and_duplicate_members_fail_closed(self):
        for raw in (b"", b" "*131073, b"\xff", b'{"schema":1,"schema":2}',
                    b"NaN", b"["*2000):
            with self.subTest(prefix=raw[:10]), self.assertRaises(ValueError):
                verify_partition(raw)


if __name__ == "__main__":
    unittest.main()
