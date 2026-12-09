#!/usr/bin/env python3
"""Reconcile every two-arm terminal outcome; do not infer study effectiveness."""
import argparse
from collections import Counter, defaultdict
import json
from pathlib import Path

import authorability_heldout_intake as intake

CAP = 3_000_000
STATUS = frozenset({"pass", "wrong", "out_of_scope", "invalid_action",
                   "unsupported", "timeout", "runtime_error", "no_candidate"})
JUDGED = frozenset({"pass", "wrong", "out_of_scope"})
COUNTERS = ("input_tokens", "output_tokens", "elapsed_ms")
ROW = {"wave", "task", "arm", "outcome", "trace_sha256", "candidate_sha256",
       "judge_receipt_sha256", "judge_sha256", *COUNTERS}


def check(ok, message):
    if not ok:
        raise ValueError(message)


def read(path):
    with path.open("rb") as f:
        raw = f.read(CAP + 1)
    check(len(raw) <= CAP, "input exceeds byte limit")
    return json.loads(raw, object_pairs_hook=intake.unique_keys, parse_constant=intake.bad_number)


def validate_outcome(row, slot):
    check(type(row) is dict and set(row) == ROW, "unknown outcome shape")
    status = row["outcome"]
    check(type(status) is str and status in STATUS, "unknown outcome status")
    check(intake.pin(row["trace_sha256"]), "attempt must pin its complete trace")
    check(row["judge_sha256"] == slot["judge_sha256"], "wrong judge package for assigned task")
    if status in JUDGED:
        check(intake.pin(row["candidate_sha256"]) and intake.pin(row["judge_receipt_sha256"]),
              "judged candidate and blind receipt pins required")
    else:
        check(row["candidate_sha256"] is None and row["judge_receipt_sha256"] is None,
              "unjudged outcome cannot carry a judged candidate")
    for key in COUNTERS:
        value = row[key]
        check(value is None or type(value) is int and 0 <= value <= 2**53-1,
              "unreported counters must be null; reported counters must be nonnegative integers")


def reduction(design, ledger):
    # Recreate assignments independently; never trust the outcome ledger to
    # define the denominator or a caller-supplied preview to enumerate trials.
    frozen = intake.preview(design)
    pin = intake.sha(intake.encoded(frozen))
    check(type(ledger) is dict and set(ledger) == {"schema","preview_sha256","mode","outcomes"},
          "unexpected ledger fields")
    check(ledger["schema"] == "aether.authorability-paired-outcomes/v1" and ledger["preview_sha256"] == pin,
          "ledger does not match exact proposed preview")
    check(ledger["mode"] in ("synthetic_control","recorded_unsealed_observations"), "bad ledger mode")
    slots={(row["wave"],row["task"],row["arm"]):row for row in frozen["schedule"]}
    outcomes=ledger["outcomes"]
    check(type(outcomes) is list and len(outcomes) == len(slots),
          "all scheduled episodes require a terminal outcome")
    observed={}
    traces=set()
    judges=set()
    for row in outcomes:
        check(type(row) is dict and all(type(row.get(k)) is str for k in ("wave","task","arm")),
              "invalid outcome identity")
        key=tuple(row[k] for k in ("wave","task","arm"))
        check(key in slots and key not in observed, "unknown or duplicate assigned episode")
        validate_outcome(row,slots[key])
        trace, judge = row["trace_sha256"],row["judge_receipt_sha256"]
        check(trace not in traces and (judge is None or judge not in judges),
              "duplicate trace or blind receipt")
        traces.add(trace)
        if judge is not None:
            judges.add(judge)
        observed[key]=row
    pairs=defaultdict(list)
    for (wave,task,arm), info in slots.items():
        if arm!="text":
            continue
        pair=(observed[wave,task,"text"],observed[wave,task,"semantic"])
        for group in ("all","block:"+info["block"],"family:"+info["family"]):
            pairs[wave,group].append(pair)
    result={}
    for wave in intake.WAVES:
        groups={}
        for (key,group), rows in sorted(pairs.items()):
            if key!=wave:
                continue
            counts=Counter((a["outcome"]=="pass",b["outcome"]=="pass") for a,b in rows)
            text_only,semantic_only=counts[True,False],counts[False,True]
            groups[group]={"clusters":len(rows),"both_pass":counts[True,True],
                "text_only":text_only,"semantic_only":semantic_only,"neither_pass":counts[False,False],
                "point_difference":{"numerator":semantic_only-text_only,"denominator":len(rows)}}
        arms={}
        for arm in intake.ARMS:
            rows=[row for (k,_,a),row in observed.items() if k==wave and a==arm]
            stats={}
            for name in COUNTERS:
                present=[r[name] for r in rows if r[name] is not None]
                stats[name]={"reported":len(present),"missing":len(rows)-len(present),
                             "sum_reported":sum(present) if present else None}
            arms[arm]={"outcome_counts":dict(sorted(Counter(r["outcome"] for r in rows).items())),
                       "assignment_count":len(rows),"counters":stats}
        result[wave]={"arms":arms,"strata":groups}
    return {"schema":"aether.authorability-paired-counts/v1",
            "status":"descriptive_counts_only_no_claim",
            "mode":ledger["mode"],"preview_sha256":pin,
            "assigned_episodes":len(slots),"waves":result}


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("intake",type=Path)
    p.add_argument("outcomes",type=Path)
    a=p.parse_args()
    try:
        r=reduction(read(a.intake),read(a.outcomes))
    except (OSError,ValueError,TypeError,RecursionError) as e:
        p.exit(1,"paired reconciliation refused: "+str(e)+"\n")
    print(json.dumps(r,sort_keys=True,indent=2))


if __name__=="__main__":
    main()
