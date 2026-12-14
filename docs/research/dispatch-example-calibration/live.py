"""One matched, local-only public dispatch rehearsal. No retries."""
import http.client
import json
from pathlib import Path
import secrets
import socket
import subprocess
import sys
import tempfile
import time

from body_capture import capture_body, evidence_body

root, repo, cli, out, preflight_out = (Path(p).resolve() for p in sys.argv[1:])
full_argv = sys.argv
sys.argv = [sys.argv[0], str(repo), str(cli), str(out)]
try:
    import preflight as p
finally:
    sys.argv = full_argv

contract = json.loads((p.ROOT/"protocol.json").read_bytes())
limits = contract["limits"]
runner = root/"local-model/llama-b13075/llama-server.exe"
weights = root/"local-model/granite-3.3-8b-instruct-Q4_K_M.gguf"


def file_sha(path):
    import hashlib
    d = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1024*1024), b""):
            d.update(block)
    return d.hexdigest()


for asset, exact in ((runner, contract["runner_sha256"]), (weights, contract["weights_sha256"])):
    if file_sha(asset) != exact:
        raise ValueError("local model pin mismatch")

p.REPO, p.CLI, p.OUT, p.BASE = repo, cli, out, out/"base"
out.mkdir()
p.BASE.mkdir()
init = {name:(preflight_out/"base"/name).read_bytes() for name in (*p.SRC,p.CASE)}
seed = (preflight_out/"source-seed.stdout").read_bytes()
frozen = json.loads((p.ROOT/"offline-freeze.json").read_bytes())
assert (p.ROOT/"offline-freeze.json").read_bytes() == (preflight_out/"offline-freeze.json").read_bytes()
assert file_sha(p.ROOT/"preflight.py") == frozen["harness_sha256"]
assert file_sha(p.ROOT/"protocol.json") == frozen["protocol_sha256"]
assert file_sha(cli) == p.CLI_SHA == frozen["cli_sha256"]
assert p.digest(seed) == frozen["seed_sha256"]
assert {n:p.digest(b) for n,b in init.items()} == frozen["source_sha256"]
assert all((p.ROOT/n).read_bytes() == init[n] for n in (p.MAIN,p.LIB,p.CASE))
assert frozen["codec"] == p.codec.schema()
for n,b in init.items():
    (p.BASE/n).write_bytes(b)
for name in ("offline-freeze.json","control-summary.json","partition-audit.json","public-examples.json"):
    assert (p.ROOT/name).read_bytes() == (preflight_out/name).read_bytes()
controls = json.loads((p.ROOT/"control-summary.json").read_bytes())
assert set(controls) == {"baseline","reference","equivalent","hardcoded","wrong"}
assert all(controls[n]["failed_probes"] == controls[n]["failed_transport"] == 0
           for n in ("reference","equivalent"))
assert controls["hardcoded"]["failed_probes"] == 21
audited, audit = p.verify_partition((preflight_out/"partition-input.json").read_bytes())
assert audit == json.loads((p.ROOT/"partition-audit.json").read_bytes())
assert audited == (p.ROOT/"public-examples.json").read_bytes()
assert contract["order"] == ["text","semantic"]
assert limits["calls_per_arm"] == 1 and limits["retries_per_arm"] == 0
numbered = {n: "\n".join(f"{i} {line}" for i,line in enumerate(init[n].decode().splitlines(),1))
            for n in (p.MAIN,p.LIB)}
anchors = {n:init[n].decode().splitlines().index(line)+1 for n,line in p.OLD.items()}
inspection = json.loads(p.command("inspect-call",cli,"project","inspect-call",p.CASE,
                                  "--line",str(anchors[p.MAIN]),cwd=p.BASE))
assert inspection["schema"] == "aether.project-call-inspection/v2"
assert inspection["caller"]["sourceSha256"] == p.digest(init[p.MAIN])
assert inspection["callee"]["sourceSha256"] == p.digest(init[p.LIB])
assert inspection["manifestSha256"] == p.digest(init[p.CASE])
assert inspection["artifactSha256"] == controls["baseline"]["artifact_sha256"]
assert inspection["caller"]["binding"] == "score" and inspection["caller"]["line"] == anchors[p.MAIN]
schema = p.codec.schema()
system = "Edit a small Aether application. Return only the declared JSON object."
common = (contract["task"] + "\n"
          + f"Slots: caller for main.ae line {anchors[p.MAIN]}; excess for priority.ae line {anchors[p.LIB]}. "
          + "caller: call(arg1 integer). excess: compare(arg1 left name, arg2 right name) "
          + "or compare_fixed(arg1 integer); less compares left < right. "
          + "Return both slots, each with op and its arguments, no extra fields.\n"
          + "Behavior examples (dispatch receives units; priority receives units and limit):\n"
          + audited.decode("ascii") + "\n"
          + "\n".join(f"{k}\n{v}" for k,v in numbered.items()))
extra = ("\nVerified call: "
         + json.dumps({"arguments":inspection["arguments"],"callee":inspection["callee"]["export"]},
                      sort_keys=True,separators=(",",":")))
order = contract["order"]
messages = {arm:[{"role":"system","content":system},
                 {"role":"user","content":common+(extra if arm=="semantic" else "")}] for arm in order}
assert all(sum(message["content"].count(audited.decode("ascii")) for message in m) == 1
           for m in messages.values())
assert messages["semantic"][1]["content"] == messages["text"][1]["content"] + extra


def json_bytes(o):
    return json.dumps(o,separators=(",",":"),sort_keys=True,allow_nan=False).encode("ascii")


key = secrets.token_hex(32)
with socket.socket() as sock:
    sock.bind(("127.0.0.1",0))
    port = sock.getsockname()[1]
response_max = 2*1024*1024


def request(label, path, obj=None, auth=True, timeout=15):
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=timeout)
    headers = {"Content-Type":"application/json"}
    if auth:
        headers["Authorization"] = "Bearer " + key
    t = time.monotonic_ns()
    try:
        conn.request("GET" if obj is None else "POST",path,
                     None if obj is None else json_bytes(obj),headers)
        sock = conn.sock
        resp = conn.getresponse()
        body = capture_body(resp, sock, response_max, t / 1e9 + timeout)
        data = evidence_body(body, key.encode())
        if body.status != "complete" or data is None:
            if data is not None:
                (out/(label+".partial.http")).write_bytes(data)
            p.dump(label+"-body-failure.json", {
                "http_status": resp.status, "body_status": body.status,
                "observed_prefix_bytes": len(body.data), "body_withheld": data is None,
            })
            if data is None:
                raise ValueError("response body withheld")
            if body.status == "timeout":
                raise TimeoutError("response body timed out")
            raise ValueError("response body " + body.status)
        (out/(label+".http")).write_bytes(data)
        p.dump(label+"-wire.json", {"http_status":resp.status,"elapsed_ns":time.monotonic_ns()-t})
        return resp.status,json.loads(data)
    except Exception as error:
        p.dump(label+"-wire-error.json", {"type":type(error).__name__,
                                         "elapsed_ns":time.monotonic_ns()-t})
        raise
    finally:
        conn.close()


results = {}
packets = {arm:{"model":"local","messages":messages[arm],"seed":contract["seed"],
                "temperature":0,"cache_prompt":False,"stream":False,
                "max_tokens":limits["completion_cap_tokens_each"],
                "response_format":{"type":"json_schema","json_schema":{
                    "name":"dispatch","strict":True,"schema":schema}}} for arm in order}
for arm, packet in packets.items():
    (out/(arm+"-request.json")).write_bytes(json_bytes(packet)+b"\n")
with tempfile.TemporaryDirectory(prefix="aether-dispatch-") as tmp:
    secret = Path(tmp)/"key"
    secret.write_text(key+"\n",encoding="ascii")
    with (out/"runner.out.txt").open("xb") as stdout,(out/"runner.err.txt").open("xb") as stderr:
        child = subprocess.Popen([runner,"-m",weights,"--host","127.0.0.1","--port",str(port),
                                  "-t",str(limits["cpu_threads"]),"--parallel","1","-ngl","0",
                                  "-c","4096","--alias","local","--api-key-file",secret],
                                 cwd=runner.parent,creationflags=subprocess.CREATE_NO_WINDOW,
                                 stdout=stdout,stderr=stderr)
        try:
            deadline = time.monotonic()+90
            readiness = 0
            while time.monotonic()<deadline and child.poll() is None:
                readiness += 1
                try:
                    status, report = request(f"health-{readiness}","/health",timeout=2)
                    if status == 200 and report.get("status") == "ok":
                        break
                except (ValueError, OSError, http.client.HTTPException):
                    pass
                time.sleep(0.5)
            else:
                raise RuntimeError("runner readiness deadline")
            status, _ = request("auth-negative","/v1/chat/completions",{},auth=False)
            assert status == 401
            secret.unlink()
            token_counts = {}
            for arm in order:
                status, envelope = request(arm+"-render","/apply-template",{"messages":messages[arm]})
                assert status == 200 and type(envelope["prompt"]) is str
                status, counts = request(arm+"-count","/tokenize",{
                    "content":envelope["prompt"],"add_special":True,"parse_special":True})
                assert status == 200 and all(type(x) is int for x in counts["tokens"])
                token_counts[arm] = len(counts["tokens"])
            p.dump("admission.json", {"order":order,"counts":token_counts,
                "contract_sha256":file_sha(p.ROOT/"protocol.json"),
                "controls_sha256":file_sha(preflight_out/"control-summary.json"), "scored_receipt_sha256":audit["input_sha256"], "public_examples_sha256":audit["public_sha256"], "grader_sha256":frozen["harness_sha256"], "live_sha256":file_sha(Path(__file__)),
                "request_sha256":{arm:p.digest(json_bytes(packet)) for arm,packet in packets.items()}})
            if max(token_counts.values()) > limits["prompt_admission_cap_tokens_each"]:
                raise ValueError("rendered prompt exceeds frozen common cap")
            for arm in order:
                t = time.monotonic_ns()
                row = {"outcome":"request_failure","prompt_tokens":None,"completion_tokens":None}
                try:
                    status, raw = request(arm+"-reply","/v1/chat/completions",packets[arm],
                        timeout=limits["request_communication_deadline_seconds"])
                    if status != 200:
                        raise RuntimeError("model server rejected request")
                    row["outcome"] = "format_failure"
                    row["prompt_tokens"] = raw.get("usage",{}).get("prompt_tokens")
                    row["completion_tokens"] = raw.get("usage",{}).get("completion_tokens")
                    if type(row["prompt_tokens"]) is not int or not 1 <= row["prompt_tokens"] <= limits["prompt_admission_cap_tokens_each"]:
                        raise ValueError("runtime prompt exceeds frozen cap or missing token usage")
                    choice = raw["choices"][0]
                    if (type(row["completion_tokens"]) is not int
                            or not 0 < row["completion_tokens"] <= limits["completion_cap_tokens_each"]):
                        raise ValueError("runtime completion exceeds frozen cap or missing token usage")
                    if choice["finish_reason"] != "stop":
                        raise ValueError("model response did not finish")
                    changes = p.edits(choice["message"]["content"].encode("utf8"))
                    if not changes:
                        row["outcome"] = "unchanged"
                        raise ValueError("unchanged")
                    row["outcome"] = "writer_or_judge_failure"
                    tree = p.make_tree(arm,changes,arm,init)
                    grade = p.grade(arm,tree,seed)
                    row["artifact_sha256"] = grade["artifact_sha256"]
                    row["cache_tokens"] = raw.get("timings",{}).get("cache_n")
                    row["checked"] = {}
                    for record in grade["probes"]:
                        key_label = record["split"]+"_"+record["surface"]
                        stats = row["checked"].setdefault(key_label,{"pass":0,"total":0})
                        stats["total"] += 1
                        stats["pass"] += record["actual"] == record["expected"]
                    row["checked"]["transport"] = {"total":len(grade["transport"]),
                        "pass":sum(record["actual"] == record["expected"] for record in grade["transport"])}
                    row["outcome"] = "pass" if all(v["total"] == v["pass"] for v in row["checked"].values()) else "wrong"
                except (ValueError,KeyError,IndexError,TypeError,OSError,http.client.HTTPException,
                        subprocess.SubprocessError,RuntimeError,AssertionError) as error:
                    row["error_type"] = type(error).__name__
                    if type(error) is ValueError:
                        row["format_reason"] = str(error)
                    if isinstance(error, (TimeoutError,subprocess.TimeoutExpired)):
                        row["outcome"] += "_timeout"
                row["elapsed_ns"] = time.monotonic_ns()-t
                results[arm] = row
                p.dump(arm+"-outcome.json",row)
        finally:
            if child.poll() is None:
                child.terminate()
                try:
                    child.wait(10)
                except subprocess.TimeoutExpired:
                    child.kill()
                    child.wait(10)
            p.dump("outcomes.json", {"results":results,"runner_exit":child.returncode,
                                     "status":"public qualification; not a holdout"})
for path in out.rglob("*"):
    if path.is_file() and key.encode() in path.read_bytes():
        raise RuntimeError("local auth appears in a captured file")
print(json.dumps(results,sort_keys=True))
