#!/usr/bin/env python3
"""Pin candidate corpus sources without manufacturing held-out tasks."""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess

PIN="d7413555d64493d0432a169b64dd6baf9b740648"
POOLS=(
    ("cross_package","package routing and caller/definition interface","calibration_only",
     ("examples/workspace/aether.workspace.json","examples/workspace/app/main.ae",
      "examples/workspace/util/whole.ae","examples/package-publish/source/lib/math.ae"),
     "Shipped demos are useful preflights but too small and closely related to count as empirical clusters."),
    ("api_data","bounded JSON value and record representation","source_review",
     ("stdlib/json.ae","stdlib/json_scan.ae","stdlib/json_canon.ae","stdlib/import_json_test.ae"),
     "One closely related module group. New behavior specifications and an independent oracle are still missing."),
    ("application_behavior","pure local state-transition rules","source_review",
     ("platforms/sef/scheduler.ae","platforms/sef/engine_test.ae"),
     "Only deterministic local data transforms; no external execution. The referenced test is a public baseline, not a blind judge."),
    ("state_persistence","published save and replay baseline","quarantined",
     ("platforms/cgp/save.ae","showcases/gate_drill/console.ae"),
     "Related to previously scored or calibrated work. A separate unseen application and data model must supply the held-out wave."),
)
ARCHIVE=("docs/research/multi-family-authoring-preflight/"
         "cgp-matched-context-live-evidence/results.json")


def blob(repo,path):
    return subprocess.check_output(["git","-C",str(repo),"show",PIN+":"+path])


def sha(data):
    return hashlib.sha256(data).hexdigest()


def inventory(repo):
    pools=[]
    for family,shape,status,paths,why in POOLS:
        sources={}
        for path in paths:
            raw=blob(repo,path)
            sources[path]={"bytes":len(raw),"sha256":sha(raw)}
        pools.append(dict(family=family,scope=shape,disposition=status,reason=why,sources=sources))
    pilot=blob(repo,ARCHIVE)
    tests=json.loads(pilot)
    if len(tests)!=4 or {(r["case"],r["arm"]) for r in tests}!={
         ("runtime","ordinary"),("runtime","semantic"),("foundations","ordinary"),("foundations","semantic")}:
        raise ValueError("unexpected public archive")
    milliseconds=[round(r["total_seconds"]*1000) for r in tests]
    average_ms=sum(milliseconds)//len(milliseconds)
    illustrative=[dict(episodes_per_wave=n,
            observed_short_pilot_profile_ms=n*average_ms,ends_within_study_budget_not_established=True)
                  for n in (384,512,768)]
    return dict(schema="aether.authorability-sourcing-audit/v1",
        status="candidate_inventory_not_heldout_registration",pinned_git_commit=PIN,
        pools=pools,eligibility=dict(attested_tasks=0,registered_primary=0,registered_replication=0),
        engineering_time_only=dict(published_archive_sha256=sha(pilot),trace_count=len(tests),
                                  pilot_ms=milliseconds,illustrative=illustrative))


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("repository",type=Path)
    p.add_argument("output",type=Path)
    a=p.parse_args()
    result=inventory(a.repository.resolve(strict=True))
    with a.output.open("x",encoding="utf-8",newline="\n") as f:
        json.dump(result,f,indent=2,sort_keys=True);f.write("\n")


if __name__=="__main__":
    main()
