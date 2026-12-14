#!/usr/bin/env python3
"""Reconcile every two-arm terminal outcome; do not infer study effectiveness."""
import argparse
from collections import Counter, defaultdict
import json
from pathlib import Path
import re

import authorability_blind_judge as blind

import authorability_heldout_intake as intake

CAP = 3_000_000
STATUS = frozenset({"pass", "wrong", "out_of_scope", "invalid_action",
                   "unsupported", "timeout", "runtime_error", "no_candidate"})
JUDGED = frozenset({"pass", "wrong", "out_of_scope"})
OUTAGES = frozenset({"timeout", "runtime_error"})
LEDGER_V1 = "aether.authorability-paired-outcomes/v1"
LEDGER_V2 = "aether.authorability-paired-outcomes/v2"
RECEIPT_KEYS = {"schema", "opaque_id", "recipe_sha256", "candidate_sha256", "outcome", "stage", "phases"}
PHASES = ("build", "public", "hidden")
TRACE_SCHEMA = "aether.authorability-attempt-trace/v1"
TRACE_LIMIT = 128 * 1024 * 1024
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


def validate_outcome(row, slot, *, bound):
    check(type(row) is dict and set(row) == ROW, "unknown outcome shape")
    status = row["outcome"]
    check(type(status) is str and status in STATUS, "unknown outcome status")
    check(intake.pin(row["trace_sha256"]), "attempt must pin its complete trace")
    check(row["judge_sha256"] == slot["judge_sha256"], "wrong judge package for assigned task")
    pins = row["candidate_sha256"], row["judge_receipt_sha256"]
    no_receipt = all(value is None for value in pins)
    complete = all(intake.pin(value) for value in pins)
    if status in JUDGED:
        check(complete, "judged candidate and blind receipt pins required")
    elif bound and status in OUTAGES:
        check(no_receipt or complete, "outage receipt must have both candidate and receipt pins")
    else:
        check(no_receipt, "unjudged outcome cannot carry a judged candidate")
    for key in COUNTERS:
        value = row[key]
        check(value is None or type(value) is int and 0 <= value <= 2**53-1,
              "unreported counters must be null; reported counters must be nonnegative integers")


def checked_file(directory, name):
    path = directory / name
    check(not path.is_symlink() and path.is_file() and path.resolve().parent == directory,
          "sealed receipt or process log is missing or indirect")
    return path


def verify_receipt(row, vault):
    # Only digest-derived, single-level lookup in an operator-selected archive.
    pin = row["judge_receipt_sha256"]
    directory = vault / pin
    check(not directory.is_symlink() and directory.is_dir() and directory.resolve().parent == vault,
          "missing or indirect receipt directory")
    receipt = checked_file(directory, "receipt.json")
    with receipt.open("rb") as f:
        raw = f.read(65537)
    check(len(raw) <= 65536 and intake.sha(raw) == pin, "blind receipt bytes do not match ledger pin")
    item = blind.parse(raw)
    check(type(item) is dict and set(item) == RECEIPT_KEYS
          and item["schema"] == "aether.authorability-blind-receipt/v1", "unknown blind receipt")
    check(type(item["opaque_id"]) is str and re.fullmatch(r"[a-f0-9]{32}", item["opaque_id"]),
          "invalid opaque receipt id")
    check(item["candidate_sha256"] == row["candidate_sha256"]
          and item["recipe_sha256"] == row["judge_sha256"]
          and item["outcome"] == row["outcome"], "receipt candidate, recipe, or result mismatch")
    phases, stage, outcome = item["phases"], item["stage"], item["outcome"]
    check(type(phases) is dict and phases.keys() <= set(PHASES)
          and type(stage) is str, "unknown receipt stages")
    expected = {phase for phase in PHASES if phase in phases}
    if stage in PHASES:
        check("build" in expected and stage in expected
              and all(PHASES.index(p) <= PHASES.index(stage) for p in expected),
              "receipt stops at wrong phase")
        check(outcome in ({"wrong"} | OUTAGES), "unexpected phase outcome")
    else:
        early = {"source_inventory": "out_of_scope", "immutable_source": "out_of_scope", "no_change": "wrong"}
        if stage == "complete":
            check(outcome == "pass" and {"build", "hidden"} <= expected, "incomplete passing receipt")
        else:
            check(stage in early and outcome == early[stage] and not expected, "invalid early decision")
    for phase, log in phases.items():
        check(type(log) is dict and set(log) == {"status", "exit_code", "stdout", "stderr"},
              "unknown process receipt shape")
        status, code = log["status"], log["exit_code"]
        check((status == "exit" and type(code) is int)
              or (status in ("timeout", "launch_error") and code is None), "invalid process terminal state")
        if phase != stage:
            check(status == "exit" and code == 0, "nonterminal subprocess was not successful")
        elif outcome == "timeout":
            check(status == "timeout", "judge timeout missing subprocess timeout")
        elif outcome == "wrong":
            check(status == "exit" and code != 0, "wrong phase lacks failed subprocess")
        else:
            check(status in ("exit", "launch_error"), "runtime error inconsistent with subprocess")
        for stream in ("stdout", "stderr"):
            expected_log = log[stream]
            check(type(expected_log) is dict and set(expected_log) == {"sha256", "bytes"}
                  and intake.pin(expected_log["sha256"]) and type(expected_log["bytes"]) is int
                  and 0 <= expected_log["bytes"] <= 128 * 1024 * 1024, "invalid process log pin")
            path = checked_file(directory, f"{phase}.{stream}")
            check(path.stat().st_size == expected_log["bytes"]
                  and blind.file_info(path) == expected_log, "process log bytes do not match receipt")
    return item["opaque_id"]


def verify_trace(row, preview_sha, vault):
    pin = row["trace_sha256"]
    directory = vault / pin
    check(not directory.is_symlink() and directory.is_dir() and directory.resolve().parent == vault,
          "missing or indirect attempt trace directory")
    with checked_file(directory, "trace.json").open("rb") as f:
        raw = f.read(65537)
    check(len(raw) <= 65536 and intake.sha(raw) == pin,
          "attempt trace bytes do not match ledger pin")
    trace = blind.parse(raw)
    check(type(trace) is dict and set(trace) == {"schema", "preview_sha256", "episode", "transcript"}
          and trace["schema"] == TRACE_SCHEMA, "unknown attempt trace shape")
    episode = {k: row[k] for k in ROW - {"trace_sha256"}}
    check(trace["preview_sha256"] == preview_sha
          and intake.encoded(trace["episode"]) == intake.encoded(episode),
          "attempt trace preview or episode mismatch")
    transcript = trace["transcript"]
    check(type(transcript) is dict and set(transcript) == {"sha256", "bytes"}
          and intake.pin(transcript["sha256"]) and type(transcript["bytes"]) is int
          and 0 <= transcript["bytes"] <= TRACE_LIMIT, "invalid attempt transcript pin")
    path = checked_file(directory, "transcript.bin")
    check(path.stat().st_size == transcript["bytes"]
          and blind.file_info(path) == transcript, "attempt transcript bytes do not match trace")


def reduction(design, ledger, archive=None, trace_archive=None):
    # Recreate assignments independently; never trust the outcome ledger to
    # define the denominator or a caller-supplied preview to enumerate trials.
    frozen = intake.preview(design)
    pin = intake.sha(intake.encoded(frozen))
    check(type(ledger) is dict and set(ledger) == {"schema","preview_sha256","mode","outcomes"},
          "unexpected ledger fields")
    check(ledger["schema"] in (LEDGER_V1, LEDGER_V2) and ledger["preview_sha256"] == pin,
          "ledger does not match exact proposed preview")
    bound = ledger["schema"] == LEDGER_V2
    check(bound == (archive is not None), "exact receipt archive required for v2 only")
    archive = archive.resolve(strict=True) if bound else None
    check(not bound or archive.is_dir(), "receipt archive must be a directory")
    if trace_archive is not None:
        check(bound, "attempt trace archive also requires v2 receipt binding")
        trace_archive = trace_archive.resolve(strict=True)
        check(trace_archive.is_dir(), "attempt trace archive must be a directory")
    check(ledger["mode"] in ("synthetic_control","recorded_unsealed_observations"), "bad ledger mode")
    slots={(row["wave"],row["task"],row["arm"]):row for row in frozen["schedule"]}
    outcomes=ledger["outcomes"]
    check(type(outcomes) is list and len(outcomes) == len(slots),
          "all scheduled episodes require a terminal outcome")
    observed={}
    traces=set()
    judges=set()
    opaque_ids=set()
    for row in outcomes:
        check(type(row) is dict and all(type(row.get(k)) is str for k in ("wave","task","arm")),
              "invalid outcome identity")
        key=tuple(row[k] for k in ("wave","task","arm"))
        check(key in slots and key not in observed, "unknown or duplicate assigned episode")
        validate_outcome(row,slots[key],bound=bound)
        trace, judge = row["trace_sha256"],row["judge_receipt_sha256"]
        check(trace not in traces and (judge is None or judge not in judges),
              "duplicate trace or blind receipt")
        traces.add(trace)
        if trace_archive is not None:
            verify_trace(row, pin, trace_archive)
        if judge is not None:
            judges.add(judge)
            if bound:
                opaque = verify_receipt(row, archive)
                check(opaque not in opaque_ids, "duplicate opaque receipt id")
                opaque_ids.add(opaque)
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
            if bound:
                arms[arm]["judge_receipt_counts"] = dict(sorted(Counter(
                    r["outcome"] for r in rows if r["judge_receipt_sha256"] is not None).items()))
                arms[arm]["unjudged_counts"] = dict(sorted(Counter(
                    r["outcome"] for r in rows if r["judge_receipt_sha256"] is None).items()))
        result[wave]={"arms":arms,"strata":groups}
    version = 3 if trace_archive is not None else 2 if bound else 1
    return {"schema":f"aether.authorability-paired-counts/v{version}",
            "status":"descriptive_counts_only_no_claim",
            "mode":ledger["mode"],"preview_sha256":pin,
            "assigned_episodes":len(slots),"waves":result}


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("intake",type=Path)
    p.add_argument("outcomes",type=Path)
    p.add_argument("--receipt-archive", type=Path, help="private digest-keyed folder required for v2 ledgers")
    p.add_argument("--trace-archive", type=Path, help="private digest-keyed archive for every attempt")
    a=p.parse_args()
    try:
        r=reduction(read(a.intake),read(a.outcomes),a.receipt_archive,a.trace_archive)
    except (OSError,ValueError,TypeError,RecursionError) as e:
        p.exit(1,"paired reconciliation refused: "+str(e)+"\n")
    print(json.dumps(r,sort_keys=True,indent=2))


if __name__=="__main__":
    main()
