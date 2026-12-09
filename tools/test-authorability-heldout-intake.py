#!/usr/bin/env python3
"""Synthetic intake tests: not model, power, provenance, or outcome evidence."""
from collections import Counter, defaultdict
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

import authorability_heldout_intake as m


def pin(label):
    return m.sha(label.encode())


def fixture():
    tasks = []
    for wave in m.WAVES:
        for block in m.BLOCKS:
            for family in m.FAMILIES:
                for i in range(2):
                    name=f"{wave}-{block}-{family}-{i}"
                    tasks.append(dict(task=name,cluster="cluster/"+name,family=family,wave=wave,
                        block=block,application=f"app-{i}",exposure="withheld_attested",
                        source_sha256=pin(name+"s"),judge_sha256=pin(name+"j"),provenance_sha256=pin(name+"p")))
    return dict(schema="aether.authorability-heldout-intake/v1",allocation_seed_sha256=pin("seed"),
                power_design_sha256=pin("power"),model_weights_sha256={w:pin(w) for w in m.WAVES},
                clusters_per_cell=2, calibration=[dict(cluster="retired",source_sha256=pin("old"))],tasks=tasks)


class IntakeTests(unittest.TestCase):
    def test_balanced_pairing_and_order_invariance(self):
        design=fixture()
        baseline=m.preview(design)
        self.assertEqual(baseline["clusters_per_wave"],16)
        self.assertEqual(baseline["slots_total"],64)
        self.assertEqual(baseline["status"],"inventory_preview_not_sealed_registration")
        reversed_design={**design,"tasks":design["tasks"][::-1]}
        self.assertEqual(m.preview(reversed_design),baseline)
        cells,pairs=defaultdict(Counter),defaultdict(list)
        for slot in baseline["schedule"]:
            pairs[slot["task"]].append(slot)
            if slot["position"]==1:
                cells[slot["wave"],slot["block"],slot["family"]][slot["arm"]]+=1
        self.assertEqual(len(cells),16)
        self.assertTrue(all(x=={"text":1,"semantic":1} for x in cells.values()))
        for a,b in pairs.values():
            self.assertNotEqual(a["arm"],b["arm"])
            for key in ("source_sha256","judge_sha256","pair_seed","model_sha256"):
                self.assertEqual(a[key],b[key])

    def test_refusals(self):
        changes={
          "exposure": lambda d: d["tasks"][0].update(exposure="previously_seen"),
          "calibration cluster": lambda d: d["tasks"][0].update(cluster="retired"),
          "calibration fixture": lambda d: d["tasks"][0].update(source_sha256=pin("old")),
          "replication sibling": lambda d: d["tasks"][-1].update(cluster=d["tasks"][0]["cluster"]),
          "replication clone": lambda d: d["tasks"][-1].update(source_sha256=d["tasks"][0]["source_sha256"]),
          "judge reused": lambda d: d["tasks"][-1].update(judge_sha256=d["tasks"][0]["judge_sha256"]),
          "weight reused": lambda d: d["model_weights_sha256"].update(replication=pin("primary")),
          "missing evidence": lambda d: d["tasks"][0].pop("provenance_sha256"),
          "cell imbalance": lambda d: d["tasks"][0].update(block="b"),
          "majority overlap": lambda d: [row.update(application="one") for row in d["tasks"]],
          "boolean size": lambda d: d.update(clusters_per_cell=True),
          "path alias": lambda d: d["tasks"][0].update(cluster="foo/../retired"),
        }
        for label, modify in changes.items():
            with self.subTest(label=label):
                candidate=fixture()
                modify(candidate)
                with self.assertRaises(ValueError):
                    m.preview(candidate)

    def test_cli_fails_without_partial_stdout(self):
        with tempfile.TemporaryDirectory() as tmp:
            f=Path(tmp)/"duplicate.json"
            f.write_text('{"schema":1,"schema":2}',encoding="utf-8")
            proc=subprocess.run([sys.executable,"-B",m.__file__,str(f)],capture_output=True)
            self.assertEqual(proc.returncode,1)
            self.assertEqual(proc.stdout,b"")
            self.assertIn(b"duplicate JSON field",proc.stderr)
            f.write_text(json.dumps(fixture()),encoding="utf-8")
            ok=subprocess.run([sys.executable,"-B",m.__file__,str(f)],capture_output=True)
            self.assertEqual(ok.returncode,0,ok.stderr)
            self.assertEqual(json.loads(ok.stdout),m.preview(fixture()))


if __name__ == "__main__":
    unittest.main()
