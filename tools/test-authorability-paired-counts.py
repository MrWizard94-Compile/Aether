#!/usr/bin/env python3
"""Synthetic only: full-denominator, wrong-identity, and provenance controls."""
import base64
import importlib.util
import json
from pathlib import Path
import tempfile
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



def archive_receipt(root, row, *, opaque=None, outcome=None, log_bytes=b""):
    outcome = outcome or row["outcome"]
    phase = "build"
    terminal = {"pass": "exit", "timeout": "timeout", "runtime_error": "launch_error"}[outcome]
    if outcome == "pass":
        stage = "complete"
        phases = ("build", "hidden")
    else:
        stage = phase
        phases = (phase,)
    record = {k: {"status": terminal, "exit_code": 0 if terminal == "exit" else None,
                  "stdout": {"sha256": intake.sha(log_bytes), "bytes": len(log_bytes)},
                  "stderr": {"sha256": intake.sha(b""), "bytes": 0}} for k in phases}
    raw = m.blind.json_bytes({
        "schema": "aether.authorability-blind-receipt/v1",
        "opaque_id": opaque or controls.pin(row["trace_sha256"] + "/opaque")[:32],
        "recipe_sha256": row["judge_sha256"], "candidate_sha256": row["candidate_sha256"],
        "outcome": outcome, "stage": stage, "phases": record,
    })
    pin = intake.sha(raw)
    artifact = root / pin
    artifact.mkdir()
    (artifact / "receipt.json").write_bytes(raw)
    for name in phases:
        (artifact / f"{name}.stdout").write_bytes(log_bytes)
        (artifact / f"{name}.stderr").write_bytes(b"")
    row["judge_receipt_sha256"] = pin
    return artifact


def bound_demo(root):
    spec, ledger = demo()
    ledger["schema"] = m.LEDGER_V2
    for row in ledger["outcomes"]:
        if row["outcome"] == "pass":
            archive_receipt(root, row)
    text_row = next(r for r in ledger["outcomes"] if r["wave"] == "primary" and r["arm"] == "text")
    text_row.update(outcome="timeout", candidate_sha256=controls.pin("partially graded"))
    timeout = archive_receipt(root, text_row, log_bytes=b"stopped part way through")
    return spec, ledger, text_row, timeout


class BoundReceipts(unittest.TestCase):
    def test_keeps_judge_timeout_distinct_from_prejudge_error(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            d, l, timed, _ = bound_demo(root)
            r = m.reduction(d, l, root)
            self.assertEqual(r["assigned_episodes"], 64)
            self.assertEqual(r["waves"]["primary"]["arms"]["text"]["judge_receipt_counts"], {"timeout": 1})
            self.assertEqual(r["waves"]["primary"]["arms"]["text"]["unjudged_counts"], {"runtime_error": 15})
            self.assertEqual(r["waves"]["primary"]["strata"]["all"]["semantic_only"], 16)
            self.assertEqual(r, m.reduction(d, {**l, "outcomes": l["outcomes"][::-1]}, root))
            with self.assertRaisesRegex(ValueError, "for v2 only"):
                m.reduction(d, l)
            with self.assertRaisesRegex(ValueError, "cannot carry"):
                m.reduction(d, {**l, "schema": m.LEDGER_V1})
            timed["candidate_sha256"] = None
            with self.assertRaisesRegex(ValueError, "both candidate and receipt pins"):
                m.reduction(d, l, root)

    def test_preserves_and_binds_replayed_actual_product_runtime_error(self):
        # Use the prior genuine closed-project public test compiler failure,
        # not an invented runtime error. Other slots remain synthetic.
        path = Path(__file__).resolve().parents[1] / "docs" / "research" / "authorability-sourcing"
        capture = json.loads((path / "blind-judge-setup-failure.json").read_bytes())
        record = capture["observed"]
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            d, l, _, _ = bound_demo(root)
            row = next(r for r in l["outcomes"] if r["wave"] == "replication" and r["arm"] == "text")
            old_recipe = row["judge_sha256"]
            for item in d["tasks"] + l["outcomes"]:
                if item["judge_sha256"] == old_recipe:
                    item["judge_sha256"] = record["recipe_sha256"]
            l["preview_sha256"] = intake.sha(intake.encoded(intake.preview(d)))
            raw = m.blind.json_bytes(record)
            pin = intake.sha(raw)
            row.update(candidate_sha256=record["candidate_sha256"], judge_receipt_sha256=pin)
            dest = root / pin
            dest.mkdir()
            (dest / "receipt.json").write_bytes(raw)
            for filename, info in capture["logs"].items():
                (dest / filename).write_bytes(base64.b64decode(info["base64"], validate=True))
            r = m.reduction(d, l, root)
            self.assertEqual(r["waves"]["replication"]["arms"]["text"]["judge_receipt_counts"], {"runtime_error": 1})
            self.assertEqual(r["waves"]["replication"]["strata"]["all"]["neither_pass"], 16)

    def test_rejects_missing_changed_and_misattributed_receipts(self):
        for fault in ("missing log", "changed log", "changed receipt", "wrong candidate",
                      "wrong status", "wrong recipe", "duplicate opaque"):
            with self.subTest(fault=fault), tempfile.TemporaryDirectory() as folder:
                root = Path(folder)
                d, l, row, artifact = bound_demo(root)
                p = artifact / "receipt.json"
                if fault == "missing log":
                    (artifact / "build.stdout").unlink()
                elif fault == "changed log":
                    (artifact / "build.stdout").write_bytes(b"x" * len(b"stopped part way through"))
                elif fault == "changed receipt":
                    p.write_bytes(p.read_bytes() + b"\n")
                elif fault == "wrong candidate":
                    row["candidate_sha256"] = controls.pin("not the submitted file")
                elif fault == "wrong status":
                    row["outcome"] = "runtime_error"
                elif fault == "wrong recipe":
                    original = row["judge_sha256"]
                    wrong = controls.pin("unassigned judge")
                    for item in d["tasks"] + l["outcomes"]:
                        if item["judge_sha256"] == original:
                            item["judge_sha256"] = wrong
                    l["preview_sha256"] = intake.sha(intake.encoded(intake.preview(d)))
                else:
                    other = next(r for r in l["outcomes"] if r["outcome"] == "pass")
                    another = root / other["judge_receipt_sha256"] / "receipt.json"
                    copy_id = json.loads(another.read_bytes())["opaque_id"]
                    archive_receipt(root, row, opaque=copy_id)
                with self.assertRaises(ValueError):
                    m.reduction(d, l, root)


if __name__=="__main__":
    unittest.main()
