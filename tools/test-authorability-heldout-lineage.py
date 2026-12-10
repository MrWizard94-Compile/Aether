"""Synthetic provenance controls only; no task is admitted and no model runs."""
import json
from pathlib import Path
import runpy
import subprocess
import sys
import tempfile
import unittest

import authorability_heldout_lineage as m

FIXTURE = runpy.run_path(str(Path(__file__).with_name("test-authorability-heldout-intake.py")))["fixture"]


def digest(name):
    return m.sha(name.encode("ascii"))


def fixture():
    intake = FIXTURE()
    calibration = [{**row, "lineage_sha256": [digest("public-lineage")]}
                   for row in intake["calibration"]]
    candidates = []
    for row in intake["tasks"]:
        ticket = {key: row[key] for key in ("cluster", "source_sha256", "judge_sha256")}
        ticket.update(lineage_sha256=[digest("origin-" + row["task"])],
                      source_author="author", judge_author="judge", reviewer="reviewer",
                      review_evidence_sha256=digest("review-" + row["task"]))
        row["provenance_sha256"] = m.sha(m.encoded(ticket))
        candidates.append(ticket)
    return intake, dict(schema="aether.authorability-lineage/v1",
                        calibration=calibration, candidates=candidates)


class ReviewTests(unittest.TestCase):
    def test_complete_receipt_reordering_does_not_change_it(self):
        intake, ledger = fixture()
        result = m.audit(intake, ledger)
        self.assertEqual(result["candidate_records"], 32)
        self.assertEqual(result["status"], "declarations_checked_not_independence_or_admission")
        self.assertNotIn("public-lineage", json.dumps(result))
        self.assertNotIn("source_author", json.dumps(result))
        ledger["candidates"].reverse()
        self.assertEqual(m.audit(intake, ledger), result)

    def test_renamed_calibration_with_new_source_is_refused(self):
        intake, ledger = fixture()
        row = ledger["candidates"][0]
        row["lineage_sha256"] = ledger["calibration"][0]["lineage_sha256"]
        intake["tasks"][0]["provenance_sha256"] = m.sha(m.encoded(row))
        m.preview(intake)  # Exact source hashes and cluster IDs still differ.
        with self.assertRaisesRegex(ValueError, "reuses declared calibration lineage"):
            m.audit(intake, ledger)

    def test_replication_sibling_with_distinct_bytes_is_refused(self):
        intake, ledger = fixture()
        row = ledger["candidates"][-1]
        row["lineage_sha256"] = ledger["candidates"][0]["lineage_sha256"]
        intake["tasks"][-1]["provenance_sha256"] = m.sha(m.encoded(row))
        m.preview(intake)
        with self.assertRaisesRegex(ValueError, "reuse declared task lineage"):
            m.audit(intake, ledger)

    def test_refuses_unbound_edit_missing_review_self_review_or_reused_receipt(self):
        cases = (
            ("candidate provenance digest", {"reviewer": "changed"}, False),
            ("distinct identities", {"reviewer": "author"}, True),
            ("candidate provenance does not match", {"judge_sha256": digest("different-judge")}, True),
            ("lineage must be", {"lineage_sha256": []}, True),
        )
        for reason, change, repin in cases:
            with self.subTest(reason=reason):
                intake, ledger = fixture()
                row = ledger["candidates"][0]
                row.update(change)
                if repin:
                    intake["tasks"][0]["provenance_sha256"] = m.sha(m.encoded(row))
                with self.assertRaisesRegex(ValueError, reason):
                    m.audit(intake, ledger)

        intake, ledger = fixture()
        row = ledger["candidates"][1]
        row["review_evidence_sha256"] = ledger["candidates"][0]["review_evidence_sha256"]
        intake["tasks"][1]["provenance_sha256"] = m.sha(m.encoded(row))
        with self.assertRaisesRegex(ValueError, "reused review evidence"):
            m.audit(intake, ledger)
        with self.assertRaisesRegex(ValueError, "candidate review coverage incomplete"):
            m.audit(intake, {**ledger, "candidates": ledger["candidates"][:-1]})
        with self.assertRaisesRegex(ValueError, "calibration coverage incomplete"):
            m.audit(intake, {**ledger, "calibration": []})

    def test_cli_rejects_duplicate_json_without_partial_receipt(self):
        intake, _ = fixture()
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            a, b = root / "intake.json", root / "ledger.json"
            a.write_text(json.dumps(intake), encoding="utf-8")
            b.write_text('{"schema":1,"schema":2}', encoding="utf-8")
            result = subprocess.run([sys.executable, "-B", m.__file__, str(a), str(b)],
                                    capture_output=True)
        self.assertEqual(result.returncode, 1)
        self.assertEqual(result.stdout, b"")
        self.assertIn(b"duplicate JSON field", result.stderr)


if __name__ == "__main__":
    unittest.main()
