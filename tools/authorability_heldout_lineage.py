#!/usr/bin/env python3
"""Check declared lineage and reviewer separation before held-out admission."""
import argparse
import json
from pathlib import Path

from authorability_heldout_intake import (
    LIMIT, bad_number, encoded, labeled, need, object_exact, pin, preview, sha, unique_keys,
)

MAX_LEDGER = 2 * LIMIT
COMMON = ("cluster", "source_sha256", "lineage_sha256")
REVIEW_FIELDS = (*COMMON, "judge_sha256", "source_author", "judge_author", "reviewer",
                 "review_evidence_sha256")


def audit(intake, ledger):
    allocation = preview(intake)
    object_exact(ledger, ("schema", "calibration", "candidates"), "invalid lineage ledger")
    need(ledger["schema"] == "aether.authorability-lineage/v1", "unknown lineage schema")
    calibration, candidates = ledger["calibration"], ledger["candidates"]
    need(type(calibration) is list and len(calibration) == len(intake["calibration"]),
         "calibration coverage incomplete")
    need(type(candidates) is list and len(candidates) == len(intake["tasks"]),
         "candidate review coverage incomplete")

    def check_common(row):
        lineage = row["lineage_sha256"]
        need(labeled(row["cluster"]) and pin(row["source_sha256"]), "invalid lineage identity")
        need(type(lineage) is list and 1 <= len(lineage) <= 12 and all(pin(x) for x in lineage)
             and lineage == sorted(set(lineage)), "lineage must be a sorted unique digest list")
        return lineage

    excluded = set()
    calibration_pairs = set()
    for row in calibration:
        object_exact(row, COMMON, "invalid calibration lineage row")
        excluded.update(check_common(row))
        calibration_pairs.add((row["cluster"], row["source_sha256"]))
    expected = {(row["cluster"], row["source_sha256"]) for row in intake["calibration"]}
    need(calibration_pairs == expected, "calibration lineage does not match intake")

    remaining = {row["cluster"]: row for row in intake["tasks"]}
    used, reviews = set(), set()
    for row in candidates:
        object_exact(row, REVIEW_FIELDS, "invalid candidate provenance row")
        lineage = check_common(row)
        task = remaining.pop(row["cluster"], None)
        need(task is not None and task["source_sha256"] == row["source_sha256"]
             and task["judge_sha256"] == row["judge_sha256"],
             "candidate provenance does not match intake")
        need(sha(encoded(row)) == task["provenance_sha256"], "candidate provenance digest mismatch")
        actors = [row[key] for key in ("source_author", "judge_author", "reviewer")]
        need(all(labeled(actor) for actor in actors) and len(set(actors)) == 3,
             "source author, judge author and reviewer must be distinct identities")
        evidence = row["review_evidence_sha256"]
        need(pin(evidence) and evidence not in reviews, "missing or reused review evidence")
        reviews.add(evidence)
        need(excluded.isdisjoint(lineage), "candidate reuses declared calibration lineage")
        need(used.isdisjoint(lineage), "candidates reuse declared task lineage")
        used.update(lineage)

    def ordered(rows):
        return sorted(rows, key=lambda row: row["cluster"])

    frozen = {**ledger, "calibration": ordered(calibration), "candidates": ordered(candidates)}
    return {"schema": "aether.authorability-lineage-receipt/v1",
            "inventory_sha256": allocation["inventory_sha256"],
            "lineage_ledger_sha256": sha(encoded(frozen)),
            "candidate_records": len(candidates), "calibration_records": len(calibration),
            "status": "declarations_checked_not_independence_or_admission"}


def load(path, limit):
    with path.open("rb") as file:
        blob = file.read(limit + 1)
    need(len(blob) <= limit, "lineage input exceeds byte limit")
    return json.loads(blob.decode("utf-8"), object_pairs_hook=unique_keys, parse_constant=bad_number)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("intake", type=Path)
    parser.add_argument("ledger", type=Path)
    args = parser.parse_args()
    try:
        output = audit(load(args.intake, LIMIT), load(args.ledger, MAX_LEDGER))
    except (OSError, ValueError, TypeError, RecursionError) as error:
        message = "missing or unreadable lineage input" if isinstance(error, OSError) else str(error)
        parser.exit(1, f"held-out lineage refused: {message}\n")
    print(json.dumps(output, sort_keys=True, indent=2))


if __name__ == "__main__":
    main()
