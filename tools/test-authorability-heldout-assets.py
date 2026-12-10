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


if __name__ == "__main__":
    unittest.main()
