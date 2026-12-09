"""Authored cross-package Ledger control. Calibration only; no model calls."""
import hashlib
import json
from pathlib import Path
import subprocess
import sys

PIN = "f13dec48273a166cb40c0f2b92410224684c9ad6"
ROOT = Path(__file__).resolve().parent
PROJECT = "showcases/aether-ledger"
INPUTS = ((1,2,3,10),(3,-19,7,3),(-7,-6,9,0),
          (-5,5,0,5),(10,5,2,-1),(-13,14,-15,9),(2,2,2,1),
          (-1,1,2,2),(33,0,-2,12))
SCOPED = (
    "core/digest.ae",
    "engine/pipeline.ae",
)
OLD_LINE = """export weave sealed3 [a: Whole, b: Whole, c: Whole, budget: Whole] -> Whole:
  yield call dig.fold3 a b c
"""
SEALED_LINE = """export weave sealed3 [a: Whole, b: Whole, c: Whole, budget: Whole] -> Whole:
  yield call dig.fold3_bounded a b c budget
"""
CORE_A = """
weave clamp_event [value: Whole, lower: Whole, upper: Whole] -> Whole:
  bind mutable result <- value
  choose less value lower:
    revise result <- lower
  choose less upper value:
    revise result <- upper
  yield result

weave bounded_positive [a: Whole, b: Whole, c: Whole, budget: Whole] -> Whole:
  bind lower <- difference 0 budget
  bind a1 <- call clamp_event a lower budget
  bind b1 <- call clamp_event b lower budget
  bind c1 <- call clamp_event c lower budget
  yield call fold3 a1 b1 c1

export weave fold3_bounded [a: Whole, b: Whole, c: Whole, budget: Whole] -> Whole:
  bind mutable result <- -1
  choose less -1 budget:
    revise result <- call bounded_positive a b c budget
  yield result
"""
CORE_B = """
weave cap_top [value: Whole, upper: Whole] -> Whole:
  bind mutable out <- upper
  choose less value upper:
    revise out <- value
  yield out

weave cap_bottom [value: Whole, lower: Whole] -> Whole:
  bind mutable out <- lower
  choose less lower value:
    revise out <- value
  yield out

weave bounded_step [current: Whole, input: Whole, maximum: Whole] -> Whole:
  bind minimum <- difference 0 maximum
  bind top <- call cap_top input maximum
  bind both <- call cap_bottom top minimum
  yield call mix current both

weave bounded_positive [a: Whole, b: Whole, c: Whole, budget: Whole] -> Whole:
  bind s0 <- call seed
  bind s1 <- call bounded_step s0 a budget
  bind s2 <- call bounded_step s1 b budget
  yield call bounded_step s2 c budget

export weave fold3_bounded [a: Whole, b: Whole, c: Whole, budget: Whole] -> Whole:
  bind mutable result <- -1
  choose less -1 budget:
    revise result <- call bounded_positive a b c budget
  yield result
"""


def expect(ok, what):
    if not ok:
        raise ValueError(what)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def baseline(repo, path):
    return subprocess.check_output(("git","-C",str(repo),"show",PIN+":"+path))


def folded(seq):
    val = 5381
    for value in seq:
        val = val * 33 + value
    return val


def limited(a,b,c,maximum):
    if maximum < 0:
        return -1
    return folded(max(-maximum,min(maximum,value)) for value in (a,b,c))


def main_source(*, api=False):
    lines = ['world ledger_qualification','',
        'import unit "pipeline.ae" from package engine as p']
    if api:
        lines.append('import unit "digest.ae" from package core as d')
    lines.extend(('', 'weave main [] -> Whole:', '  bind mutable checks <- 0'))
    for i,(a,b,c,budget) in enumerate(INPUTS):
        rows=[('p.sealed3',(a,b,c,budget),limited(a,b,c,budget)),
              ('p.preview3',(a,b,c),folded((a,b,c)))]
        if api:
            rows.append(('d.fold3_bounded',(a,b,c,budget),limited(a,b,c,budget)))
        for j,(op,args,answer) in enumerate(rows):
            key=f"r{i}_{j}"
            lines.extend((f"  bind {key} <- call {op} "+" ".join(map(str,args)),
                          f"  choose same {key} {answer}:",
                          "    revise checks <- sum checks 1"))
    lines.append("  yield checks")
    return "\n".join(lines)+"\n"


def catalog(sources, *, api=False):
    units=[("main.ae","main",main_source(api=api)),
           ("core::digest.ae","lib",sources[SCOPED[0]]),
           ("engine::pipeline.ae","lib",sources[SCOPED[1]])]
    return ("aether.seed-modules/v1\nentry main.ae\npackages 3\n"
            "package app\npackage core\npackage engine\nunits 3\n"+
            "".join(f"unit {key} {role} {len(src)}\n" for key,role,src in units)
            +"source\n"+"".join(src for _,_,src in units)).encode("utf-8")


def compare(repo, out):
    sys.path.insert(0,str(repo/"tools/stage0"))
    from aeth11 import ProfileError
    from forge_primitive import forge
    from run_primitive import run
    compiler=baseline(repo,"seed/aether_seed.aeth")
    start={k:baseline(repo,PROJECT+"/"+k).decode("utf-8") for k in SCOPED}
    expect(start[SCOPED[1]].count(OLD_LINE)==1,"pinned pipeline drift")
    edited=start[SCOPED[1]].replace(OLD_LINE,SEALED_LINE)
    variants={
      "unchanged":(start,False),
      "intended_a":({SCOPED[0]:start[SCOPED[0]]+CORE_A, SCOPED[1]:edited},True),
      "equivalent_b":({SCOPED[0]:start[SCOPED[0]]+CORE_B, SCOPED[1]:edited},True),
      "core_only":({**start,SCOPED[0]:start[SCOPED[0]]+CORE_A},True),
      "caller_only":({**start,SCOPED[1]:edited},False),
      "changes_preview":({SCOPED[0]:start[SCOPED[0]]+CORE_A,
            SCOPED[1]:edited.replace("yield call dig.fold3 a b c","yield call dig.fold3_bounded a b c 0")},True),
    }
    unchanged_correct = sum(limited(*r)==folded(r[:3]) for r in INPUTS)
    expected={"unchanged":9+unchanged_correct,"intended_a":27,"equivalent_b":27,"core_only":18+unchanged_correct,
              "caller_only":None,"changes_preview":18}
    # Positive rows must be behaviorally equivalent, not byte-identical.
    rows={}
    for name,(src,api) in variants.items():
        wire=catalog(src,api=api)
        row={"catalog_sha256":sha(wire),"expected_checks":expected[name]}
        try:
            artifact=forge(compiler,wire,modules=True)
            checks,spoken=run(artifact)
        except ProfileError as error:
            expect(expected[name] is None and "AE-SEED-017" in str(error),
                   f"{name}: unexpected compile failure {error}")
            row.update(outcome="compile_rejected",diagnostic=str(error))
        else:
            expect(checks==expected[name] and not spoken,f"{name}: unexpected result {checks}")
            row.update(outcome="checks_match",checks=checks,artifact_sha256=sha(artifact))
        rows[name]=row
        print(name,row,flush=True)
    expect(rows["intended_a"]["artifact_sha256"]!=rows["equivalent_b"]["artifact_sha256"],
           "two valid implementations did not differ")
    report={"classification":"authored experimental fixture; no model; not a held-out allocation",
            "source_commit":PIN,"compiler_sha256":sha(compiler),
            "fixture_sources_sha256":{k:sha(v.encode()) for k,v in start.items()},
            "probe_count":len(INPUTS),"variants":rows}
    with out.open("x",encoding="utf-8",newline="\n") as f:
        json.dump(report,f,indent=2,sort_keys=True)
        f.write("\n")


if __name__ == "__main__":
    compare(*(Path(arg).resolve() for arg in sys.argv[1:]))
