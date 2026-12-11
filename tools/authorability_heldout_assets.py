#!/usr/bin/env python3
"""Verify exact local study assets behind a proposed held-out task inventory."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import stat

from authorability_heldout_intake import (LIMIT, bad_number, encoded, need, pin, preview,
                                          sha, unique_keys)

from authorability_heldout_lineage import MAX_LEDGER, audit as audit_lineage, load as load_lineage

SCHEMA = "aether.authorability-heldout-assets-receipt/v1"
REVIEWED_SCHEMA = "aether.authorability-heldout-reviewed-assets-receipt/v1"
PER_OBJECT = 16 * 1024**2
TOTAL = 512 * 1024**2
BLOCK = 64 * 1024
TASK_ROLES = ("source", "judge", "provenance")


def ordinary(info, kind):
    return kind(info.st_mode) and not (
        getattr(info, "st_file_attributes", 0) & getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0))


def signature(info):
    return info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns


def measure(path, budget):
    before = path.lstat()
    need(ordinary(before, stat.S_ISREG), "expected an ordinary asset file")
    need(0 < before.st_size <= min(PER_OBJECT, budget), "asset exceeds byte budget or is empty")
    total, digest = 0, hashlib.sha256()
    with path.open("rb") as file:
        opened = os.fstat(file.fileno())
        need(ordinary(opened, stat.S_ISREG) and signature(opened) == signature(before),
             "asset changed before read")
        while True:
            block = file.read(min(BLOCK, before.st_size - total + 1))
            if not block:
                break
            total += len(block)
            need(total <= before.st_size, "asset grew during read")
            digest.update(block)
        after = os.fstat(file.fileno())
        need(total == before.st_size and signature(after) == signature(before)
             and signature(path.lstat()) == signature(before), "asset changed during read")
    return total, digest.hexdigest()


def verify(intake, assets, *, lineage=None):
    allocation = preview(intake)
    bindings = {"power_design": set([intake["power_design_sha256"]]),
                **{role: set() for role in TASK_ROLES}}
    for task in intake["tasks"]:
        for role in TASK_ROLES:
            bindings[role].add(task[role+"_sha256"])
    lineage_receipt = None
    if lineage is not None:
        lineage_receipt = audit_lineage(intake, lineage)
        bindings["review_evidence"] = {row["review_evidence_sha256"]
                                       for row in lineage["candidates"]}
    role_by_pin = {}
    for role, pins in bindings.items():
        for digest in pins:
            need(pin(digest) and digest not in role_by_pin, "asset reused across roles")
            role_by_pin[digest] = role
    assets = Path(assets)
    need(ordinary(assets.lstat(), stat.S_ISDIR), "expected an ordinary asset directory")
    total = 0
    rows = []
    for digest, role in sorted(role_by_pin.items()):
        length, observed = measure(assets/(digest+".blob"), TOTAL-total)
        need(observed == digest, "asset digest mismatch for "+role)
        total += length
        rows.append([role, digest, length])
    result = {"schema":SCHEMA, "inventory_sha256":allocation["inventory_sha256"],
            "preview_sha256":sha(encoded(allocation)),
            "asset_set_sha256":sha(encoded(rows)), "verified_bytes":total,
            "objects_by_role":{role:len(pins) for role,pins in bindings.items()},
            "status":"local_bytes_verified_not_sealed_registration"}
    if lineage_receipt is not None:
        result.update(schema=REVIEWED_SCHEMA,
                      lineage_ledger_sha256=lineage_receipt["lineage_ledger_sha256"],
                      status="local_review_bytes_verified_not_attribution_or_admission")
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("intake", type=Path)
    parser.add_argument("assets", type=Path)
    parser.add_argument("--lineage", type=Path,
                        help="also verify the review evidence bound by this private lineage ledger")
    args = parser.parse_args()
    try:
        with args.intake.open("rb") as file:
            raw = file.read(LIMIT+1)
        need(len(raw) <= LIMIT, "input exceeds byte limit")
        intake = json.loads(raw.decode("utf-8"), object_pairs_hook=unique_keys, parse_constant=bad_number)
        lineage = load_lineage(args.lineage, MAX_LEDGER) if args.lineage is not None else None
        if args.lineage is not None:
            need(type(lineage) is dict, "invalid lineage ledger")
        receipt = verify(intake, args.assets, lineage=lineage)
    except (OSError, ValueError, TypeError, RecursionError) as error:
        # OSError can carry a private local path. Do not echo the filesystem exception.
        message = "missing or unreadable local asset/intake" if isinstance(error, OSError) else str(error)
        parser.exit(1,"held-out asset check refused: "+message+"\n")
    print(json.dumps(receipt, sort_keys=True, indent=2))


if __name__ == "__main__":
    main()
