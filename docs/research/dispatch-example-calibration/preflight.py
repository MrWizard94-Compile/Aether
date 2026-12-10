
"""Offline controls for a new public dispatch calibration. No inference."""
import difflib
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys
import time

REPO, CLI, OUT = (Path(p).resolve() for p in sys.argv[1:])
ROOT = Path(__file__).resolve().parent
PIN = "f1feeebdf4039dbe25dbb46c224993e6e33d7ce2"
CLI_SHA = "79ee696091c10df5d614806c053d26f0268557c965253e817b499a24ce40f6b1"
CASE = "dispatch.project.json"
MAIN, LIB, TEXT = SRC = ("main.ae", "priority.ae", "text.ae")
BASE = OUT / "base"
OLD = {MAIN: "  bind score <- call policy.priority load 4", LIB: "  bind excess <- less 4 units"}

sys.path[:0] = [str(REPO / "tools"), str(REPO / "tools/stage0")]
from authorability_example_partition import encode, verify_partition
from authorability_operand_codec import OperandCodec, Operation, Symbol, Whole
from forge_primitive import execute, forge
from run_text_input import run
from verify_primitive import verified_program

limit = Whole(0, 120)
codec = OperandCodec({
    "caller": (Operation("call", ("  bind score <- call policy.priority load ", limit)),),
    "excess": (
        Operation("compare", ("  bind excess <- less ", Symbol(("units", "limit", "ceiling")),
                              " ", Symbol(("units", "limit", "ceiling")))),
        Operation("compare_fixed", ("  bind excess <- less ", limit, " units")),
    ),
})

PUBLIC = {"dispatch": [(4,), (7,), (8,), (121,)],
          "priority": [(5, 5), (7, 4), (7, 10), (1, 0)]}
SCORED = {"dispatch": [(n,) for n in (-1, 0, 2, 5, 6, 9, 11, 119, 120, 122, -(2**63), 2**63-1)],
          "priority": [(n, m) for m in (0, 1, 3, 6, 7, 8, 10, 30, 120)
                       for n in (0, 1, 3, 6, 7, 8, 10, 30, 120)
                       if (n, m) not in PUBLIC["priority"]]}
TRANSPORT = {"+0007": 20, "-0": 20, "00008": 60, "": 0, " 7": 0, "7\n": 0,
             "--1": 0, "9223372036854775808": 0}


def expected(surface, args):
    if surface == "dispatch":
        n, = args
        return (60 if n > 7 else 20) if 0 <= n <= 120 else 0
    units, quota = args
    return 20 if units <= quota else 60


def digest(data):
    return hashlib.sha256(data).hexdigest()


def dump(name, value):
    (OUT / name).write_bytes(encode(value) + b"\n")


def command(label, *args, cwd=REPO):
    start = time.monotonic_ns()
    try:
        proc = subprocess.run(args, cwd=cwd, capture_output=True, timeout=180)
    except subprocess.TimeoutExpired as err:
        (OUT / (label + ".stdout")).write_bytes(err.stdout or b"")
        (OUT / (label + ".stderr")).write_bytes(err.stderr or b"")
        dump(label + ".receipt.json", {"status": "timeout", "ns": time.monotonic_ns()-start})
        raise
    (OUT / (label + ".stdout")).write_bytes(proc.stdout)
    (OUT / (label + ".stderr")).write_bytes(proc.stderr)
    dump(label + ".receipt.json", {"code": proc.returncode, "ns": time.monotonic_ns()-start})
    proc.check_returncode()
    return proc.stdout


def make_tree(label, changes, writer, initial):
    tree = OUT / label
    shutil.copytree(BASE, tree)
    want = dict(initial)
    edits = []
    for path, replacement in changes.items():
        before, after = OLD[path].encode(), replacement.encode()
        if initial[path].count(before + b"\n") != 1 or before == after:
            raise ValueError("mutation slot is not unique or is unchanged")
        at = initial[path].index(before + b"\n")
        want[path] = initial[path][:at] + after + initial[path][at+len(before):]
        edits.append(dict(unit=path, expected_unit_sha256=digest(initial[path]), edits=[
            dict(start_byte=at, end_byte=at+len(before), before=OLD[path], after=replacement)]))
    if writer == "semantic":
        req = label + "-request.json"
        dump(req, dict(schema="aether.project-transaction/v2",
                       expected_project_sha256=digest(initial[CASE]), changes=edits))
        plan = json.loads(command(label+"-plan", CLI, "project", "transaction-plan",
                                  CASE, OUT/req, cwd=tree))
        bundle = OUT/(label+"-bundle.json")
        command(label+"-bundle", CLI, "project", "transaction-candidate", CASE, OUT/req,
                "--expect-plan-sha256", plan["plan_sha256"], "--output-new", bundle, cwd=tree)
        obj = json.loads(bundle.read_bytes())
        actual = {x["unit"]: x["source"].encode() for x in obj["files"]}
        assert len(obj["files"]) == len(SRC)
        assert actual == {p: want[p] for p in SRC} and obj["manifest"].encode() == initial[CASE]
        assert all((tree/p).read_bytes() == value for p, value in initial.items())
        for p, value in actual.items():
            (tree/p).write_bytes(value)
    elif writer == "text":
        patch = OUT/(label+".diff")
        patch.write_bytes("".join(line for p in changes for line in difflib.unified_diff(
            initial[p].decode().splitlines(keepends=True), want[p].decode().splitlines(keepends=True),
            "a/"+p, "b/"+p)).encode())
        for flag in ("--check", None):
            cmd = ["git", "-c", "core.autocrlf=false", "apply"]
            command(label+("-check" if flag else "-write"),
                    *cmd, *([flag] if flag else []), patch, cwd=tree)
    assert all((tree/p).read_bytes() == value for p, value in want.items())
    return tree


def grade(label, tree, seed):
    product = OUT/(label+".aeth")
    command(label+"-build", CLI, "project", "build", CASE, "--output", product, cwd=tree)
    data = {p: (tree/p).read_bytes() for p in SRC}
    header = f"aether.seed-modules/v1\nentry {MAIN}\npackages 0\nunits 3\n"
    header += "".join(f"unit {p} {'main' if p==MAIN else 'lib'} {len(data[p].decode('utf8'))}\n"
                      for p in SRC)
    artifact = forge(seed, (header+"source\n").encode()+b"".join(data.values()),
                     modules=True, text_input_output=True)
    assert artifact == product.read_bytes(), "product/stage-0 artifact disagreement"
    weaves, names, _ = verified_program(artifact, text_input_port=True)
    outcomes = {"artifact_sha256": digest(artifact), "probes": [], "transport": []}
    for part, case_set in (("public", PUBLIC), ("scored", SCORED)):
        for surface, all_args in case_set.items():
            for args in all_args:
                if surface == "dispatch":
                    actual, extra = run(artifact, object_name="units.txt",
                                        data=str(args[0]).encode("ascii"))
                else:
                    actual, extra = execute(weaves, names["m_priority_priority"], args)
                assert extra == b""
                outcomes["probes"].append(dict(surface=surface, split=part, args=args,
                                               expected=expected(surface,args), actual=actual))
    for raw, answer in TRANSPORT.items():
        actual, extra = run(artifact, object_name="units.txt", data=raw.encode("ascii"))
        assert extra == b""
        outcomes["transport"].append(dict(raw=raw, expected=answer, actual=actual))
    dump(label+"-grade.json", outcomes)
    return outcomes


def edits(raw):
    selected = codec.decode(raw)
    statements = {MAIN:selected["caller"], LIB:selected["excess"]}
    return {path: text for path, text in statements.items() if text != OLD[path]}


def main():
    OUT.mkdir()
    BASE.mkdir()
    assert digest(CLI.read_bytes()) == CLI_SHA
    initial = {p: (ROOT / p).read_bytes() for p in (MAIN, LIB, CASE)}
    initial[TEXT] = command("source-text", "git", "show", f"{PIN}:stdlib/text.ae")
    seed = command("source-seed", "git", "show", f"{PIN}:seed/aether_seed.aeth")
    for p, data in initial.items():
        (BASE / p).write_bytes(data)
    dump("offline-freeze.json", {"base": PIN, "status": "no model inference",
         "source_sha256": {p:digest(v) for p,v in initial.items()}, "seed_sha256": digest(seed),
         "cli_sha256": CLI_SHA, "protocol_sha256": digest((ROOT/"protocol.json").read_bytes()),
         "harness_sha256": digest(Path(__file__).read_bytes()), "codec": codec.schema(),
         "scope": OLD, "public": PUBLIC, "scored": SCORED, "transport": list(TRANSPORT.items())})

    grades = {"baseline": grade("baseline", BASE, seed)}
    for label, operation in {
        "reference": {"op":"compare","arg1":"limit","arg2":"units"},
        "equivalent": {"op":"compare","arg1":"ceiling","arg2":"units"},
        "hardcoded": {"op":"compare_fixed","arg1":7},
        "wrong": {"op":"compare","arg1":"units","arg2":"limit"},
    }.items():
        packet = encode({"caller":{"op":"call","arg1":7}, "excess":operation})
        (OUT/(label+".reply.json")).write_bytes(packet)
        ea = edits(packet)
        pair = [grade(key, make_tree(key, ea, writer, initial), seed)
                for writer in ("text","semantic") for key in (label+"-"+writer,)]
        assert pair[0] == pair[1], label
        grades[label] = pair[0]
    for label in ("reference","equivalent"):
        assert all(row["actual"] == row["expected"] for part in ("probes","transport")
                   for row in grades[label][part])
    assert all(row["actual"] == row["expected"] for row in grades["hardcoded"]["probes"]
               if row["surface"] == "dispatch")
    refs = grades["reference"]["probes"]
    normalized = dict(schema="aether.public-example-audit/v1",
                      arity={"dispatch":1,"priority":2}, probes=[])
    for index, row in enumerate(refs):
        observed = {}
        for label in ("reference","baseline","hardcoded","wrong"):
            siblings = grades[label]["probes"][index]
            assert all(siblings[field] == row[field] for field in ("surface","split","args","expected"))
            observed[label] = siblings["actual"]
        normalized["probes"].append({k:v for k,v in row.items() if k != "actual"} | {"outputs":observed})
    raw = encode(normalized)
    (OUT/"partition-input.json").write_bytes(raw)
    public, receipt = verify_partition(raw)
    (OUT/"public-examples.json").write_bytes(public)
    dump("partition-audit.json", receipt)
    dump("control-summary.json", {k:{"artifact_sha256":v["artifact_sha256"], "probes":len(v["probes"]),
         "failed_probes":sum(r["actual"] != r["expected"] for r in v["probes"]),
         "transport":len(v["transport"]),
         "failed_transport":sum(r["actual"] != r["expected"] for r in v["transport"])}
         for k,v in grades.items()})
    print(json.dumps(receipt, sort_keys=True))


if __name__ == "__main__":
    main()
