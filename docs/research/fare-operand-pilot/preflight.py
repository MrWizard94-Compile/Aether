"""Offline authored controls for a two-file public delivery fare calibration."""
import difflib
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys
import time

REPO, CLI, OUT = (Path(p).resolve() for p in sys.argv[1:])
OUT.mkdir()
ROOT = Path(__file__).resolve().parent
PIN = "0345492ffea5f6b7b07dc8fba3ab37384204c875"
CASE = "delivery.project.json"
SRC = ("main.ae", "tariff.ae", "text.ae")
MAIN, LIB, TEXT = SRC
BASE = OUT / "base"
BASE.mkdir()


def digest(data):
    return hashlib.sha256(data).hexdigest()


def dump(name, val):
    (OUT / name).write_text(json.dumps(val, sort_keys=True, indent=2) + "\n",
                            encoding="utf8", newline="\n")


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


initial = {p: (ROOT / p).read_bytes() for p in (*SRC[:2], CASE)}
initial[TEXT] = command("source-text", "git", "show", f"{PIN}:stdlib/text.ae")
seed = command("source-seed", "git", "show", f"{PIN}:seed/aether_seed.aeth")
assert digest(CLI.read_bytes()) == "79ee696091c10df5d614806c053d26f0268557c965253e817b499a24ce40f6b1"
for path, data in initial.items():
    (BASE / path).write_bytes(data)

sys.path.insert(0, str(REPO / "tools/stage0"))
from forge_primitive import execute, forge
from verify_primitive import verified_program
from run_text_input import run

old = {MAIN: "  bind fare <- call tariff.quote billable 4", LIB: "  yield legacy"}

sys.path.insert(0, str(REPO / "tools"))
from authorability_operand_codec import OperandCodec, Operation, Symbol, Whole

name = Symbol(("miles", "base", "doubled", "legacy", "total"))
number = Whole(-20, 30)
codec = OperandCodec({
    "caller": (Operation("call", ("  bind fare <- call tariff.quote billable ", number)),),
    "rule": (
        Operation("value", ("  yield ", name)),
        Operation("sum", ("  yield sum ", name, " ", name)),
        Operation("sum_literal", ("  yield sum ", name, " ", number)),
    ),
})


def expected_app(n):
    return (n + 12 if 0 <= n <= 60 else 0, b"")


inputs = [(str(i), expected_app(i)) for i in range(-10, 66)]
inputs += [(s, expected_app(n)) for s,n in
           (("+0",0),("-0",0),("00003",3),("+00060",60),("+00061",61),
            ("-9223372036854775808",-(2**63)),("9223372036854775807",2**63-1))]
inputs += [(s, (0,b"")) for s in
           ("","1m","2\\n"," 3","--4","+","9223372036854775808")]
direct = [(m,b) for m in (0,1,17,60,120) for b in (0,1,4,5,6,9,20)]
dump("offline-freeze.json", {
    "status": "public authored calibration; no inference",
    "source_sha256": {p: digest(v) for p,v in initial.items()},
    "seed_sha256": digest(seed), "cli_sha256": digest(CLI.read_bytes()),
    "protocol_sha256": digest((ROOT/"protocol.json").read_bytes()),
    "codec_sha256": digest((REPO/"tools/authorability_operand_codec.py").read_bytes()),
    "grader_sha256": digest(Path(__file__).read_bytes()),
    "schema": codec.schema(), "scope": old,
    "oracle": [(s,n,o.hex()) for s,(n,o) in inputs],
    "direct_oracle": [(m,b,m+2*b) for m,b in direct]})

def make_tree(label, changes, writer):
    tree = OUT / label
    shutil.copytree(BASE, tree)
    want = dict(initial)
    edits = []
    for p, replacement in changes.items():
        before, after = old[p].encode(), replacement.encode()
        assert initial[p].count(before + b"\n") == 1 and before != after
        at = initial[p].index(before + b"\n")
        want[p] = initial[p][:at] + after + initial[p][at+len(before):]
        edits.append(dict(unit=p, expected_unit_sha256=digest(initial[p]), edits=[
            dict(start_byte=at, end_byte=at+len(before), before=old[p], after=replacement)]))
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
    else:
        for p in changes:
            (tree/p).write_bytes(want[p])
    assert all((tree/p).read_bytes() == value for p, value in want.items())
    return tree


def grade(label, tree):
    product = OUT/(label+".aeth")
    command(label+"-build", CLI, "project", "build", CASE, "--output", product, cwd=tree)
    data = {p: (tree/p).read_bytes() for p in SRC}
    header = f"aether.seed-modules/v1\nentry {MAIN}\npackages 0\nunits 3\n"
    header += "".join(f"unit {p} {'main' if p==MAIN else 'lib'} {len(data[p])}\n" for p in SRC)
    artifact = forge(seed, (header+"source\n").encode()+b"".join(data.values()),
                     modules=True, text_input_output=True)
    assert artifact == product.read_bytes(), "product/stage-0 artifact disagreement"
    checks = []
    for s, want in inputs:
        got = run(artifact, object_name="distance.txt", data=s.encode("ascii"))
        checks.append(dict(input=s, actual=[got[0], got[1].hex()],
                           expected=[want[0], want[1].hex()], match=got == want))
    weaves, names, _ = verified_program(artifact, text_input_port=True)
    helpers = []
    for reading, target in direct:
        got = execute(weaves, names["m_tariff_quote"], (reading, target))
        want = (reading + 2*target, b"")
        helpers.append(dict(reading=reading, target=target, actual=[got[0], got[1].hex()],
                            expected=[want[0], want[1].hex()], match=got == want))
    fans = dict(tests=len(checks), wrong_app=sum(not c["match"] for c in checks),
                helper_tests=len(helpers), wrong_helper=sum(not c["match"] for c in helpers),
                sha256=digest(artifact))
    dump(label+"-grade.json", {**fans, "checks": checks, "helpers": helpers})
    return fans


def edits(raw):
    selected = codec.decode(raw)
    statements = {MAIN:selected["caller"], LIB:selected["rule"]}
    return {file:line for file,line in statements.items() if line != old[file]}


if __name__ == "__main__":
    results = {}
    for label, rule, success in (
        ("authored-value", {"op":"value", "arg1":"total"}, True),
        ("authored-sum", {"op":"sum", "arg1":"miles", "arg2":"doubled"}, True),
        ("hardcoded", {"op":"sum_literal", "arg1":"miles", "arg2":12}, False),
    ):
        packet = {"caller":{"op":"call", "arg1":6}, "rule":rule}
        dump(label+"-structured.json",packet)
        raw = (OUT/(label+"-structured.json")).read_bytes()
        for writer in ("text","semantic"):
            key = f"{label}-{writer}"
            results[key] = grade(key, make_tree(key, edits(raw), writer))
            row = results[key]
            assert (row["wrong_app"] + row["wrong_helper"] == 0) is success, key
            if label == "hardcoded":
                assert row["wrong_app"] == 0 < row["wrong_helper"]
        assert results[label+"-text"] == results[label+"-semantic"]
    for label, changes in (
        ("baseline",{}),
        ("caller-only",{MAIN:"  bind fare <- call tariff.quote billable 6"}),
        ("policy-only",{LIB:"  yield total"}),
    ):
        results[label] = grade(label,make_tree(label,changes,"control"))
        assert results[label]["wrong_app"] > 0, label
    dump("controls.json", results)
    print(json.dumps(results,sort_keys=True))
