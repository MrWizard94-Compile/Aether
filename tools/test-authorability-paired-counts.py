#!/usr/bin/env python3
"""Synthetic only: full-denominator, wrong-identity, and provenance controls."""
import importlib.util
from pathlib import Path
import unittest

import authorability_heldout_intake as intake
import authorability_paired_counts as m

source = Path(__file__).with_name("test-authorability-heldout-intake.py")
spec = importlib.util.spec_from_file_location("intake_controls",source)
controls = importlib.util.module_from_spec(spec)
spec.loader.exec_module(controls)


def demo():
    d=controls.fixture()
    p=intake.preview(d)
    rows=[]
    for s in p["schedule"]:
        key=s["task"]+"/"+s["arm"]
        status = "pass" if s["wave"]=="primary" and s["arm"]=="semantic" else "runtime_error"
        rows.append({k:s[k] for k in ("wave","task","arm","judge_sha256")} |
            dict(outcome=status,trace_sha256=controls.pin(key+"/trace"),
                 candidate_sha256=controls.pin(key+"/candidate") if status=="pass" else None,
                 judge_receipt_sha256=controls.pin(key+"/judge") if status=="pass" else None,
                 input_tokens=0 if status=="pass" else None,
                 output_tokens=1 if status=="pass" else None,elapsed_ms=None))
    return d,dict(schema="aether.authorability-paired-outcomes/v1",
                  preview_sha256=intake.sha(intake.encoded(p)),mode="synthetic_control",outcomes=rows)


class PairedTests(unittest.TestCase):
    def test_all_denominators_wave_split_and_missing_not_zero(self):
        design,ledger=demo()
        r=m.reduction(design,ledger)
        self.assertEqual(r["assigned_episodes"],64)
        self.assertEqual(r["status"],"descriptive_counts_only_no_claim")
        pri= r["waves"]["primary"]
        rep= r["waves"]["replication"]
        self.assertEqual(pri["strata"]["all"]["semantic_only"],16)
        self.assertEqual(rep["strata"]["all"]["neither_pass"],16)
        self.assertEqual(pri["strata"]["block:a"]["point_difference"],{"numerator":8,"denominator":8})
        self.assertEqual(pri["strata"]["family:cross_package"]["clusters"],4)
        self.assertEqual(pri["arms"]["text"]["outcome_counts"],{"runtime_error":16})
        self.assertEqual(pri["arms"]["text"]["counters"]["input_tokens"],
                         {"reported":0,"missing":16,"sum_reported":None})
        self.assertEqual(pri["arms"]["semantic"]["counters"]["input_tokens"],
                         {"reported":16,"missing":0,"sum_reported":0})
        self.assertEqual(r,m.reduction(design,{**ledger,"outcomes":ledger["outcomes"][::-1]}))

    def test_mixed_disagreement_not_family_average_of_arms(self):
        design,ledger=demo()
        for row in ledger["outcomes"]:
            if row["wave"]=="primary" and row["task"].endswith("-0"):
                key=row["task"]+"/"+row["arm"]
                good=row["arm"]=="text"
                row.update(outcome="pass" if good else "timeout",
                           candidate_sha256=controls.pin(key+"/candidate") if good else None,
                           judge_receipt_sha256=controls.pin(key+"/judge") if good else None)
        exact=m.reduction(design,ledger)["waves"]["primary"]["strata"]["all"]
        self.assertEqual(exact["semantic_only"],8)
        self.assertEqual(exact["text_only"],8)
        self.assertEqual(exact["point_difference"],{"numerator":0,"denominator":16})

    def test_reject_forged_and_incomplete(self):
        cases={
            "omitted outage":lambda d,l:l["outcomes"].pop(),
            "duplicated episode":lambda d,l:l["outcomes"].__setitem__(0,l["outcomes"][1]),
            "unassigned key":lambda d,l:l["outcomes"][0].update(task="novel"),
            "wrong preview":lambda d,l:l.update(preview_sha256=controls.pin("other")),
            "wrong judge":lambda d,l:l["outcomes"][0].update(judge_sha256=controls.pin("other")),
            "fake pass":lambda d,l:l["outcomes"][0].update(outcome="pass",judge_receipt_sha256=None),
            "duplicate trace":lambda d,l:l["outcomes"][0].update(trace_sha256=l["outcomes"][1]["trace_sha256"]),
            "boolean elapsed":lambda d,l:l["outcomes"][0].update(elapsed_ms=True),
            "negative count":lambda d,l:l["outcomes"][0].update(input_tokens=-1),
            "extra data":lambda d,l:l["outcomes"][0].update(foo=1),
        }
        for prefix, f in cases.items():
            with self.subTest(control=prefix):
                d,l=demo()
                f(d,l)
                with self.assertRaises(ValueError):
                    m.reduction(d,l)


if __name__=="__main__":
    unittest.main()
