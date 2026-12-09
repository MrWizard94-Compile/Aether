"""One-shot local Aether authorability qualification; no tool comparison."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import socket
import subprocess
import tempfile
import time

import run_bounded_agent as previous
from verify_authoring_reference import verify

rt = previous.rt
MODEL = "509287f78cb4d4cf6b3843734733b914b2c158e43e22a7f4bf5e963800894d3c"
PRODUCT = "684d1bad3a8ed3996c966e6a129fff8250dcbca0"
EXE = "4ff4a43573160cb4a59dad53670ef2a1ae9d2243b395abfd1aaed67415e29327"
SERVER = "9d404b55eeb8a2242c3706ae12b355f268ec619cbe5d2b89d610f8740d966afe"
REFERENCE = "67eaf88b509da1b4ab6c0fa0e2f18a92050841c70e48956c4b658ad9ba2ad736"
SCENE = (
    dict(name="meter-rebate", seed=941, helper="raw_bill",
         source="weave raw_bill [n: Whole] -> Whole:\n  yield product n 4\n",
         description=("For a meter reading n, call raw_bill once and apply a rebate of 5 "
                      "only to readings of at least 7 units. Otherwise return the raw bill. "
                      "Use the existing helper return value as the basis for the result."),
         public=(7, 23), cases=((0, 0), (2, 8), (6, 24), (7, 23), (8, 27), (17, 63)),
         exemplar="  bind mutable bill <- call raw_bill n\n  choose less 6 n:\n"
                  "    revise bill <- difference bill 5\n  yield bill"),
    dict(name="parcel-surcharge", seed=1291, helper="base_cost",
         source="weave base_cost [n: Whole] -> Whole:\n  yield sum n 2\n",
         description=("Call base_cost once and return its result plus a surcharge of 7 "
                      "when the base cost is strictly greater than 9. Otherwise return "
                      "the unchanged base cost. Apply the test to the helper's result."),
         public=(8, 17), cases=((0, 2), (5, 7), (7, 9), (8, 17), (9, 18), (21, 30)),
         exemplar="  bind mutable cost <- call base_cost n\n  choose less 9 cost:\n"
                  "    revise cost <- sum cost 7\n  yield cost"),
)
HEADER = "weave exercise [n: Whole] -> Whole:\n"
GRAMMAR = re.compile(r" {2,4}(?:bind |choose |revise |yield )[0-9A-Za-z_ <:\-]{1,100}")
LIMIT = 256
TIMEOUT = 120


def scaffold(scene):
    return "world qualification\n\n" + scene["source"] + "\n" + HEADER


def request(scene, reference):
    return {
        "model": "local", "seed": scene["seed"], "temperature": 0,
        "max_tokens": LIMIT, "cache_prompt": False,
        "messages": [
            {"role": "system", "content": "Write one Aether weave body. Return a JSON object "
             "with a single body string. Preserve two-space indentation, do not include the "
             "header, other source, or Markdown, and do not write comments.\n\n" + reference},
            {"role": "user", "content": scene["description"] + "\nCurrent source:\n" +
             scaffold(scene) + "  yield n\n\nExample: exercise(%d) = %d." % scene["public"]},
        ],
        "response_format": {"type": "json_schema", "json_schema": {
            "name": "aether_body", "strict": True, "schema": {"type": "object",
                "properties": {"body": {"type": "string"}}, "required": ["body"],
                "additionalProperties": False}}},
    }


def admit(reply, scene):
    def unique(pairs):
        out = {}
        for key, val in pairs:
            if key in out:
                raise ValueError("duplicate field")
            out[key] = val
        return out

    val = json.loads(reply, object_pairs_hook=unique)
    if not isinstance(val, dict) or set(val) != {"body"} or not isinstance(val["body"], str):
        raise ValueError("invalid reply shape")
    body = val["body"].removesuffix("\n")
    lines = body.split("\n")
    if not 1 <= len(lines) <= 9 or not all(GRAMMAR.fullmatch(line) for line in lines):
        raise ValueError("out-of-scope source")
    if re.findall(r"\bcall ([A-Za-z_][A-Za-z_0-9]*)", body) != [scene["helper"]]:
        raise ValueError("expected one existing helper call")
    return body


def evaluate(exe, scene, body, folder):
    """Fixed scaffold and numeric inputs; evaluate only after model exit."""
    receipts = []
    with tempfile.TemporaryDirectory() as tmp:
        temp = Path(tmp)
        def invoke(*args):
            got = subprocess.run([str(exe), *args], cwd=temp, capture_output=True,
                                 text=True, timeout=45, check=False)
            receipts.append({"argv": args, "exit_status": got.returncode,
                             "stdout": got.stdout, "stderr": got.stderr})
            return got

        for n, target in scene["cases"]:
            (temp/"exercise.ae").write_bytes((scaffold(scene) + body +
                f"\n\nweave main [] -> Whole:\n  yield call exercise {n}\n").encode())
            (temp/"exercise.aeth").unlink(missing_ok=True)
            build = invoke("compile", "exercise.ae", "--output", "exercise.aeth")
            if build.returncode:
                receipts.append({"input": n, "expected": target, "outcome": "compile"})
                continue
            run = invoke("run", "exercise.aeth")
            match = re.search(r" exited with (-?\d+)(?:\r?\n|$)", run.stdout)
            actual = int(match[1]) if match and not run.returncode else None
            receipts.append({"input": n, "expected": target, "actual": actual,
                             "outcome": "pass" if actual == target else "behavior"})
    rt.put(folder/"evaluation.json", receipts)
    outcomes = [r["outcome"] for r in receipts if "outcome" in r]
    return "pass" if outcomes == ["pass"] * len(scene["cases"]) else "not_verified"


def run(args, scene, frozen, folder):
    folder.mkdir()
    result = {"task": scene["name"], "outcome": "runtime_error"}
    t = time.monotonic()
    with (folder/"runtime.log").open("xb") as log:
        try:
            with socket.socket() as sock:
                sock.bind(("127.0.0.1", 0))
                port = sock.getsockname()[1]
            proc = subprocess.Popen([str(args.server), "-m", str(args.model), "-ngl", "0",
                "-c", "4096", "-t", "4", "--host", "127.0.0.1", "--port", str(port),
                "--parallel", "1"], cwd=args.server.parent, stdout=log, stderr=log,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            try:
                for _ in range(120):
                    if proc.poll() is not None:
                        raise RuntimeError("runtime stopped")
                    try:
                        if rt.call(port, "health").get("status") == "ok":
                            break
                    except OSError:
                        pass
                    time.sleep(.25)
                else:
                    raise TimeoutError("runtime not ready")
                rt.put(folder/"request.json", frozen)
                reply = rt.call(port, "v1/chat/completions", frozen, TIMEOUT)
                rt.put(folder/"response.json", reply)
            finally:
                if proc.poll() is None:
                    proc.terminate()
                    try:
                        proc.wait(timeout=8)
                    except subprocess.TimeoutExpired:
                        proc.kill()
                        proc.wait()
            result["usage"] = reply.get("usage")
            choice = reply["choices"][0]
            result["finish_reason"] = choice.get("finish_reason")
            try:
                body = admit(choice["message"]["content"], scene)
            except (ValueError, TypeError) as exc:
                result.update(outcome="rejected_reply", reason=str(exc))
            else:
                rt.put(folder/"candidate.json", {"body": body})
                result["outcome"] = evaluate(args.aether, scene, body, folder)
        except (OSError, RuntimeError, KeyError, IndexError, TypeError, ValueError,
                subprocess.TimeoutExpired) as exc:
            result["error_type"] = type(exc).__name__
            if type(getattr(exc, "code", None)) is int:
                result["http_error"] = exc.code
    result["elapsed_seconds"] = round(time.monotonic()-t, 3)
    rt.put(folder/"result.json", result)
    print(result, flush=True)
    return result


def main(args):
    args.aether = args.aether.resolve(strict=True)
    here = Path(__file__).resolve().parent
    reference_path = here/"authoring-language-reference.md"
    reference = reference_path.read_bytes()
    if rt.digest(args.aether) != EXE or hashlib.sha256(reference).hexdigest() != REFERENCE:
        raise ValueError("compiler or reference pin changed")
    verify(args.aether, reference_path)
    args.out.mkdir()
    if args.preflight:
        for scene in SCENE:
            body = admit(json.dumps({"body": scene["exemplar"]}), scene)
            mutant = f'  bind original <- call {scene["helper"]} n\n  yield {scene["public"][1]}'
            admit(json.dumps({"body": mutant}), scene)
            positive = args.out/(scene["name"]+"-positive")
            constant = args.out/(scene["name"]+"-constant")
            positive.mkdir()
            constant.mkdir()
            if evaluate(args.aether, scene, body, positive) != "pass":
                raise RuntimeError("valid authored control failed")
            if evaluate(args.aether, scene, mutant, constant) != "not_verified":
                raise RuntimeError("constant negative control passed")
        return
    args.server = args.server.resolve(strict=True)
    args.model = args.model.resolve(strict=True)
    if rt.digest(args.model) != MODEL or rt.digest(args.server) != SERVER:
        raise ValueError("model or local inference runtime pin changed")
    inputs = [Path(__file__), reference_path, here/"verify_authoring_reference.py",
              Path(previous.__file__), Path(previous.previous.__file__),
              previous.previous.RUNTIME_SUPPORT]
    freeze = {"classification": "public qualification only; no comparison or held-out outcomes",
              "pass_rule": "both one-shot tasks must pass every case; no retries",
              "compiler_commit": PRODUCT, "compiler_sha256": EXE, "model_sha256": MODEL,
              "server_sha256": SERVER, "cold_start": True,
              "max_tokens": LIMIT, "timeout_seconds": TIMEOUT,
              "sources": {x.name:rt.digest(x) for x in inputs},
              "allocation": [{"name":s["name"],"checks":s["cases"],
                              "request":request(s, reference.decode())} for s in SCENE]}
    rt.put(args.out/"freeze.json", freeze)
    results = [run(args, scene, item["request"], args.out/scene["name"])
               for scene, item in zip(SCENE, freeze["allocation"])]
    rt.put(args.out/"results.json", results)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    for key in ("aether", "out", "server", "model"):
        cli.add_argument("--"+key, type=Path, required=key in ("aether", "out"))
    cli.add_argument("--preflight", action="store_true")
    main(cli.parse_args())
