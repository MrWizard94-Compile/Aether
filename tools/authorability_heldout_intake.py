#!/usr/bin/env python3
"""Audit proposed disjoint task inventories and preview balanced two-arm allocation."""
import argparse
from collections import defaultdict
import hashlib
import json
from pathlib import Path
import re

FAMILIES = ("cross_package", "api_data", "application_behavior", "state_persistence")
WAVES = ("primary", "replication")
BLOCKS = ("a", "b")
ARMS = ("text", "semantic")
DIGEST = re.compile(r"[0-9a-f]{64}\Z")
IDENT = re.compile(r"[a-z0-9][a-z0-9_./-]{0,95}\Z")
LIMIT = 1_500_000
TASK = {"task", "cluster", "family", "wave", "block", "application", "exposure",
        "source_sha256", "judge_sha256", "provenance_sha256"}
FIELDS = {"schema", "allocation_seed_sha256", "model_weights_sha256",
          "power_design_sha256", "clusters_per_cell", "calibration", "tasks"}


def need(ok, reason):
    if not ok:
        raise ValueError(reason)


def object_exact(value, keys, reason):
    need(type(value) is dict and set(value) == set(keys), reason)


def pin(value):
    return type(value) is str and bool(DIGEST.fullmatch(value)) and value != "0"*64


def encoded(value):
    return (json.dumps(value, sort_keys=True, ensure_ascii=True, separators=(",", ":")) + "\n").encode("ascii")


def sha(value):
    return hashlib.sha256(value).hexdigest()


def labeled(value):
    return (type(value) is str and bool(IDENT.fullmatch(value)) and not value.endswith("/")
            and all(part not in ("", ".", "..") for part in value.split("/")))


def unique_keys(rows):
    result = {}
    for key, value in rows:
        need(key not in result, "duplicate JSON field")
        result[key] = value
    return result


def bad_number(value):
    raise ValueError("non-JSON number: "+value)


def preview(request):
    object_exact(request, FIELDS, "missing or extra design fields")
    need(request["schema"] == "aether.authorability-heldout-intake/v1", "unknown intake schema")
    need(pin(request["allocation_seed_sha256"]) and pin(request["power_design_sha256"]),
         "allocation seed and power design digests required")
    models = request["model_weights_sha256"]
    object_exact(models, WAVES, "pin one local model per wave")
    need(all(pin(x) for x in models.values()) and len(set(models.values())) == 2,
         "weights must differ between primary and replication")
    count = request["clusters_per_cell"]
    need(type(count) is int and 2 <= count <= 64 and count % 2 == 0,
         "every family/block cell needs the same even number of clusters")
    calibration = request["calibration"]
    need(type(calibration) is list and 1 <= len(calibration) <= 2048, "calibration inventory required")
    clusters, sources = set(), set()
    for row in calibration:
        object_exact(row, ("cluster", "source_sha256"), "bad calibration evidence")
        cluster, source = row["cluster"], row["source_sha256"]
        need(labeled(cluster) and pin(source), "invalid calibration cluster or source")
        need(cluster not in clusters and source not in sources, "duplicate calibration identity")
        clusters.add(cluster)
        sources.add(source)
    tasks = request["tasks"]
    need(type(tasks) is list and len(tasks) == len(FAMILIES)*len(WAVES)*len(BLOCKS)*count,
         "incomplete task inventory")
    identity, judges, cells = set(), set(), defaultdict(list)
    applications = defaultdict(set)
    for row in tasks:
        object_exact(row, TASK, "bad task inventory row")
        if any(not labeled(row[name]) for name in ("task", "cluster", "application")):
            raise ValueError("invalid task, cluster or application")
        ids = [row[k] for k in ("source_sha256", "judge_sha256", "provenance_sha256")]
        need(all(pin(x) for x in ids), "task must pin source, judge and provenance")
        family, wave, block = (row[k] for k in ("family", "wave", "block"))
        need(family in FAMILIES and wave in WAVES and block in BLOCKS, "unknown family/wave/block")
        need(row["exposure"] == "withheld_attested", "known exposure or unattested provenance")
        need(row["task"] not in identity and row["cluster"] not in clusters and ids[0] not in sources,
             "task, cluster or exact initial fixture reused")
        need(ids[1] not in judges, "sealed judge bundle reused")
        identity.add(row["task"])
        clusters.add(row["cluster"])
        sources.add(ids[0])
        judges.add(ids[1])
        cells[wave,block,family].append(row)
        applications[wave].add(row["application"])
    need(all(len(applications[w]) >= 2 for w in WAVES), "each wave requires multiple applications")
    schedule = []
    seed = request["allocation_seed_sha256"]
    for wave in WAVES:
        for block in BLOCKS:
            for family in FAMILIES:
                cell = cells[wave,block,family]
                need(len(cell) == count, "family/wave/block quota mismatch")
                def key(row):
                    return sha(encoded([seed,wave,block,family,row["task"]])), row["task"]
                for rank, task in enumerate(sorted(cell,key=key)):
                    order = ARMS if rank % 2 == 0 else ARMS[::-1]
                    pair_seed = int(sha(encoded([seed,"trial",wave,task["task"]]))[:8],16) & 0x7fffffff
                    for position, arm in enumerate(order,1):
                        schedule.append({**task,"arm":arm,"position":position,"pair_seed":pair_seed,
                                         "model_sha256":models[wave]})
    canonical = {**request,"tasks":sorted(tasks,key=lambda x:x["task"]),
                 "calibration":sorted(calibration,key=lambda x:x["cluster"])}
    return {"schema":"aether.authorability-heldout-preview/v1",
            "status":"inventory_preview_not_sealed_registration",
            "inventory_sha256":sha(encoded(canonical)), "power_design_sha256":request["power_design_sha256"],
            "clusters_per_wave":len(BLOCKS)*len(FAMILIES)*count,
            "slots_total":len(schedule), "schedule":schedule}


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("intake",type=Path)
    a=p.parse_args()
    try:
        with a.intake.open("rb") as f:
            data=f.read(LIMIT+1)
        need(len(data)<=LIMIT,"input exceeds byte limit")
        result=preview(json.loads(data,object_pairs_hook=unique_keys,parse_constant=bad_number))
    except (OSError,ValueError,TypeError,RecursionError) as e:
        p.exit(1,"held-out intake refused: "+str(e)+"\n")
    print(json.dumps(result,sort_keys=True,indent=2))


if __name__ == "__main__":
    main()
