"""Replay the archive verifier against intact, missing and tampered evidence."""
import json
from pathlib import Path
import shutil
import tempfile
import unittest
from verify_archive import audit

ARCHIVE = Path(__file__).resolve().parent

class ArchiveTests(unittest.TestCase):
    def test_recomputed_rates(self):
        report = audit(ARCHIVE)
        self.assertEqual((report["arms"]["plain"]["pass"], report["arms"]["semantic"]["pass"]), (2,6))
        self.assertEqual(report["pairs"], {"plain only":2, "semantic only":6})

    def test_missing_and_tampered_receipts(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder) / "archive"
            shutil.copytree(ARCHIVE, root)
            p = root / "pilot-02/branch-1-plain-response.json"
            original = p.read_bytes()
            p.write_bytes(original + b" ")
            with self.assertRaisesRegex(ValueError, "artifact byte mismatch"):
                audit(root)
            p.unlink()
            with self.assertRaises(FileNotFoundError):
                audit(root)

    def test_misleading_summary_refused(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder) / "archive"
            shutil.copytree(ARCHIVE, root)
            p = root / "summary.json"
            summary = json.loads(p.read_bytes())
            summary["arms"]["semantic"]["pass"] = 8
            p.write_text(json.dumps(summary), encoding="utf-8")
            with self.assertRaisesRegex(ValueError,"summary differs"):
                audit(root)

if __name__ == "__main__":
    unittest.main()
