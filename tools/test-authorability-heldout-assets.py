#!/usr/bin/env python3
"""Synthetic byte integrity checks; not a model run or sealed registration."""
import json
from pathlib import Path
import runpy
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

import authorability_heldout_assets as m

FIXTURE = runpy.run_path(str(Path(__file__).with_name("test-authorability-heldout-intake.py")))["fixture"]


def populate(root, design):
    materials = {"power":design["power_design_sha256"]}
    for task in design["tasks"]:
        for role, suffix in (("source","s"),("judge","j"),("provenance","p")):
            materials[task["task"]+suffix] = task[role+"_sha256"]
    for name, digest in materials.items():
        (root/(digest+".blob")).write_bytes(name.encode("ascii"))


class AssetTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory(prefix="aether-assets-test-")
        self.addCleanup(self.directory.cleanup)
        self.root = Path(self.directory.name)
        self.design = FIXTURE()
        populate(self.root,self.design)

    def asset(self, role):
        return self.root/(self.design["tasks"][0][role+"_sha256"]+".blob")

    def test_full_receipt_and_order_invariance(self):
        a = m.verify(self.design,self.root)
        self.assertEqual(a["objects_by_role"], {"source":32,"judge":32,"provenance":32,"power_design":1})
        self.assertEqual(a["verified_bytes"],sum(p.stat().st_size for p in self.root.iterdir()))
        self.assertEqual(a["status"],"local_bytes_verified_not_sealed_registration")
        self.assertNotIn(str(self.root),json.dumps(a))
        self.assertNotIn(self.design["tasks"][0]["judge_sha256"],json.dumps(a))
        self.design["tasks"].reverse()
        self.assertEqual(m.verify(self.design,self.root),a)

    def test_same_length_corruption(self):
        f = self.asset("judge")
        f.write_bytes(b"x"*f.stat().st_size)
        with self.assertRaisesRegex(ValueError,"digest mismatch for judge"):
            m.verify(self.design,self.root)

    def test_missing_asset_cli_returns_no_partial_receipt(self):
        self.asset("provenance").unlink()
        intake = self.root/"intake.json"
        intake.write_text(json.dumps(self.design),encoding="utf-8")
        r = subprocess.run([sys.executable,"-B",m.__file__,str(intake),str(self.root)],capture_output=True)
        self.assertEqual(r.returncode,1)
        self.assertEqual(r.stdout,b"")
        self.assertIn(b"missing or unreadable",r.stderr)
        self.assertNotIn(str(self.root).encode(),r.stderr)

    def test_role_mixing_refused_before_reading(self):
        row = self.design["tasks"][0]
        row["judge_sha256"] = row["source_sha256"]
        with patch.object(m,"measure",side_effect=AssertionError("opened an asset")):
            with self.assertRaisesRegex(ValueError,"reused across roles"):
                m.verify(self.design,self.root)

    def test_empty_and_budgets(self):
        with patch.object(m,"PER_OBJECT",1):
            with self.assertRaisesRegex(ValueError,"byte budget"):
                m.verify(self.design,self.root)
        with patch.object(m,"TOTAL",64):
            with self.assertRaisesRegex(ValueError,"byte budget"):
                m.verify(self.design,self.root)
        self.asset("source").write_bytes(b"")
        with self.assertRaisesRegex(ValueError,"empty"):
            m.verify(self.design,self.root)

    def test_directory_instead_of_blob(self):
        f = self.asset("source")
        f.unlink()
        f.mkdir()
        with self.assertRaisesRegex(ValueError,"ordinary asset file"):
            m.verify(self.design,self.root)

    def test_valid_cli(self):
        intake = self.root/"intake.json"
        intake.write_text(json.dumps(self.design),encoding="utf-8")
        r = subprocess.run([sys.executable,"-B",m.__file__,str(intake),str(self.root)],capture_output=True)
        self.assertEqual(r.returncode,0,r.stderr)
        self.assertEqual(json.loads(r.stdout),m.verify(self.design,self.root))


class ReviewedAssetTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory(prefix="aether-reviewed-assets-test-")
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        fixture = runpy.run_path(str(Path(__file__).with_name("test-authorability-heldout-lineage.py")))
        self.design, self.lineage = fixture["fixture"]()
        (self.root / (self.design["power_design_sha256"] + ".blob")).write_bytes(b"power")
        for task, row in zip(self.design["tasks"], self.lineage["candidates"], strict=True):
            for role, data in (("source", (task["task"] + "s").encode("ascii")),
                               ("judge", (task["task"] + "j").encode("ascii")),
                               ("provenance", m.encoded(row)),
                               ("review_evidence", ("review-" + task["task"]).encode("ascii"))):
                pin = row["review_evidence_sha256"] if role == "review_evidence" else task[role + "_sha256"]
                self.assertEqual(m.sha(data), pin)
                (self.root / (pin + ".blob")).write_bytes(data)

    def verify(self):
        return m.verify(self.design, self.root, lineage=self.lineage)

    def review_file(self):
        return self.root / (self.lineage["candidates"][0]["review_evidence_sha256"] + ".blob")

    def cli(self, ledger):
        intake_file = self.root / "intake.json"
        ledger_file = self.root / "lineage.json"
        intake_file.write_bytes(m.encoded(self.design))
        ledger_file.write_bytes(m.encoded(ledger))
        return subprocess.run([sys.executable, "-B", m.__file__, str(intake_file), str(self.root),
                               "--lineage", str(ledger_file)], capture_output=True)

    def test_combined_receipt_is_private_and_order_invariant(self):
        result = self.verify()
        self.assertEqual(result["schema"], m.REVIEWED_SCHEMA)
        self.assertEqual(result["objects_by_role"]["review_evidence"], 32)
        self.assertEqual(result["verified_bytes"], sum(p.stat().st_size for p in self.root.iterdir()))
        self.assertEqual(result["lineage_ledger_sha256"],
                         m.audit_lineage(self.design, self.lineage)["lineage_ledger_sha256"])
        self.assertEqual(result["status"], "local_review_bytes_verified_not_attribution_or_admission")
        rendered = json.dumps(result)
        for hidden in (str(self.root), "source_author", self.lineage["candidates"][0]["review_evidence_sha256"]):
            self.assertNotIn(hidden, rendered)
        self.design["tasks"].reverse()
        self.lineage["candidates"].reverse()
        self.assertEqual(self.verify(), result)
        result_cli = self.cli(self.lineage)
        self.assertEqual(result_cli.returncode, 0, result_cli.stderr)
        self.assertEqual(json.loads(result_cli.stdout), result)

    def test_missing_review_cannot_get_reviewed_receipt(self):
        self.review_file().unlink()
        self.assertEqual(m.verify(self.design, self.root)["schema"], m.SCHEMA)
        result = self.cli(self.lineage)
        self.assertEqual(result.returncode, 1)
        self.assertEqual(result.stdout, b"")
        self.assertNotIn(str(self.root).encode(), result.stderr)

    def test_same_size_review_rewrite_refused(self):
        f = self.review_file()
        f.write_bytes(b"x" * f.stat().st_size)
        with self.assertRaisesRegex(ValueError, "digest mismatch for review_evidence"):
            self.verify()

    def test_explicit_null_does_not_fall_back_to_legacy_cli(self):
        result = self.cli(None)
        self.assertEqual(result.returncode, 1)
        self.assertEqual(result.stdout, b"")
        self.assertIn(b"invalid lineage ledger", result.stderr)

    def test_lineage_rejection_precedes_assets(self):
        self.lineage["candidates"][0]["reviewer"] = "changed"
        with patch.object(m, "measure", side_effect=AssertionError("opened asset")):
            with self.assertRaisesRegex(ValueError, "provenance digest mismatch"):
                self.verify()

    def test_review_evidence_cannot_alias_a_different_role(self):
        row = self.lineage["candidates"][0]
        row["review_evidence_sha256"] = self.design["tasks"][0]["source_sha256"]
        self.design["tasks"][0]["provenance_sha256"] = m.sha(m.encoded(row))
        with patch.object(m, "measure", side_effect=AssertionError("opened asset")):
            with self.assertRaisesRegex(ValueError, "reused across roles"):
                self.verify()


if __name__ == "__main__":
    unittest.main()
